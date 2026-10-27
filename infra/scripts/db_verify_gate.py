"""make db-load·db-verify·smoke: 적재 결과를 판정하고 실패하면 비정상 종료한다(data/db/admin/README.md 7절 보완 1).

data/db/verify.sql은 결과를 출력만 해서 없는 load_id나 불일치 행이 있어도 종료코드 0이다. 이 스크립트는
조회 계정(watt_readonly)으로 같은 data/db/verify.sql을 실행해 기록을 남기고, 아래를 검사한다.

  1. pipeline.loads에 그 load_id 행이 정확히 1건
  2. status = VALIDATED, upstream_quality가 UNREVIEWED 또는 REVIEWED
  3. evidence_build_id가 validation.json과 같음(--load-dir를 줄 때)
  4. verify.sql의 "-- 0행이어야 함:" 쿼리가 4개이고 모두 0행

"0행이어야 함" 쿼리는 data/db/verify.sql에서 그대로 읽는다(검사 기준은 데이터 파트 파일 하나). 표준 라이브러리만 쓴다.
psql은 compose의 db-tool 컨테이너에서 실행한다. 비밀번호는 컨테이너 환경변수에서 읽어 명령줄에 남지 않는다.

  uv run python infra/scripts/db_verify_gate.py --load-dir out/db-load/<UTC시각>
  uv run python infra/scripts/db_verify_gate.py --load-id <load_id>
  uv run python infra/scripts/db_verify_gate.py --latest
"""

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERIFY_SQL = ROOT / "data" / "db" / "verify.sql"
ZERO_ROW_MARK = "-- 0행이어야 함:"
EXPECTED_ZERO_QUERIES = 4
STATUS_OK = "VALIDATED"
QUALITY_OK = ("UNREVIEWED", "REVIEWED")
READONLY_PSQL = (
    'PGPASSWORD=$(printenv WATT_READONLY_DB_PASSWORD) exec psql -X -q -At -F "\t" '
    '-v ON_ERROR_STOP=1 -U watt_readonly "$@"'
)


def zero_row_queries(sql_text):
    """verify.sql에서 '0행이어야 함' 주석 바로 아래 쿼리를 (설명, 쿼리)로 꺼낸다. 블록은 빈 줄로 나뉜다."""
    found = []
    for block in sql_text.split("\n\n"):
        lines = block.strip().splitlines()
        if lines and lines[0].startswith(ZERO_ROW_MARK):
            found.append((lines[0][len(ZERO_ROW_MARK) :].strip(), "\n".join(lines[1:]).strip().rstrip(";")))
    return found


def psql_readonly(compose, args, stdin=None):
    cmd = [*compose, "run", "--rm", "--no-deps", "-T", "db-tool", "sh", "-c", READONLY_PSQL, "psql", *args]
    return subprocess.run(cmd, input=stdin, capture_output=True, text=True, cwd=ROOT)


def fail(message):
    print(f"DB_VERIFY_FAILED: {message}", file=sys.stderr)
    return 1


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument(
        "--load-dir", type=Path, help="data/db/etl.py 출력 폴더(validation.json으로 load_id·evidence_build_id 확인)"
    )
    g.add_argument("--load-id", help="판정할 load_id")
    g.add_argument("--latest", action="store_true", help="pipeline.loads에서 가장 최근 적재")
    p.add_argument("--compose", default="docker compose", help='compose 명령(기본 "docker compose")')
    a = p.parse_args()
    compose = shlex.split(a.compose)

    expected_build = None
    if a.load_dir:
        report = json.loads((a.load_dir / "validation.json").read_text(encoding="utf-8"))
        load_id, expected_build = report.get("load_id"), report.get("evidence_build_id")
        if not load_id:
            return fail(f"{a.load_dir}/validation.json에 load_id가 없음")
    elif a.latest:
        proc = psql_readonly(compose, ["-c", "SELECT load_id FROM pipeline.loads ORDER BY created_at DESC LIMIT 1"])
        if proc.returncode or not proc.stdout.strip():
            return fail(f"최근 적재를 찾지 못함: {proc.stderr.strip() or 'pipeline.loads 비어 있음'}")
        load_id = proc.stdout.strip()
    else:
        load_id = a.load_id
    print(f"load_id: {load_id}")

    # 사람이 볼 기록: verify.sql 전체 출력
    proc = psql_readonly(compose, ["-v", f"load_id={load_id}", "-f", "/work/data/db/verify.sql"])
    print("--- data/db/verify.sql (watt_readonly)")
    print(proc.stdout.rstrip())
    if proc.returncode:
        return fail(f"verify.sql 실행 실패(종료코드 {proc.returncode}): {proc.stderr.strip()}")

    zero = zero_row_queries(VERIFY_SQL.read_text(encoding="utf-8"))
    if len(zero) != EXPECTED_ZERO_QUERIES:
        return fail(
            f'verify.sql의 "0행이어야 함" 쿼리가 {len(zero)}개(기대 {EXPECTED_ZERO_QUERIES}). verify.sql이 바뀌었으면 이 판정을 함께 고친다'
        )
    parts = [
        "SELECT 'load_rows', count(*) FROM pipeline.loads WHERE load_id = :'load_id';",
        "SELECT 'load_state', status || '|' || upstream_quality || '|' || evidence_build_id"
        " FROM pipeline.loads WHERE load_id = :'load_id';",
    ]
    parts += [f"SELECT 'zero{i}', count(*) FROM ({q}) q;" for i, (_, q) in enumerate(zero)]
    proc = psql_readonly(compose, ["-v", f"load_id={load_id}", "-f", "-"], stdin="\n".join(parts) + "\n")
    if proc.returncode:
        return fail(f"판정 쿼리 실패(종료코드 {proc.returncode}): {proc.stderr.strip()}")
    got = dict(line.split("\t", 1) for line in proc.stdout.splitlines() if "\t" in line)

    problems = []
    if got.get("load_rows") != "1":
        problems.append(f"pipeline.loads 행 {got.get('load_rows')}건(기대 1)")
    else:
        status, quality, build = got.get("load_state", "||").split("|", 2)
        if status != STATUS_OK:
            problems.append(f"status {status}(기대 {STATUS_OK})")
        if quality not in QUALITY_OK:
            problems.append(f"upstream_quality {quality}(기대 {'·'.join(QUALITY_OK)})")
        if expected_build and build != expected_build:
            problems.append(f"evidence_build_id {build}(validation.json {expected_build})")
        print(f"적재 행: status={status} upstream_quality={quality} evidence_build_id={build}")
    for i, (label, _) in enumerate(zero):
        n = got.get(f"zero{i}")
        print(f"0행이어야 함 [{label}]: {n}행")
        if n != "0":
            problems.append(f'"{label}" {n}행(기대 0)')

    if problems:
        return fail("; ".join(problems))
    print("DB_VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
