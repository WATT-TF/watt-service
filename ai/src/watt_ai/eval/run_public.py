"""Execute the public question file as runtime input and publish one report."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from watt_contracts import load_schema, schema_path
from watt_data.paths import provided_files, public_questions_path

from ..core.config import ROLES, llm_settings
from ..core.planning.rules import QueryPlanner
from .leakage import audit_generation_sources
from .run_item import ERROR_KEYS, ROOT, TERMINAL_STATUSES, TIME_LIMIT_S, error_item, run_child

GENERATOR_ID = "watt-grounded-v1"
# 2: 문항별 process·answer_file·recorded_model, 리포트 run_environment·recorded_models 추가,
#    code_sha256이 하위 패키지까지 포함, 버전 해시는 실행 시작 시점 값
REPORT_VERSION = 2
# 코드 해시 대상: 채점 경로 소스
CODE_ROOTS = (ROOT / "ai" / "src" / "watt_ai" / "core", ROOT / "data" / "src" / "watt_data" / "query")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _schema() -> dict[str, Any]:
    return load_schema()


def _files() -> dict[str, Path]:
    return provided_files()


def _digest_items(items: list[dict[str, Any]]) -> str:
    stable = [
        {key: item.get(key) for key in ("query_id", "status", "figures", "evidence", "data_caveats", "plan")}
        for item in items
    ]
    return hashlib.sha256(_canonical(stable)).hexdigest()


def _publish_no_replace(temp_path: Path, final_path: Path) -> None:
    """Atomically publish a completed report without replacing an existing one.

    Windows rename is atomic within one volume and refuses an existing target.
    This also works in restricted Windows environments where hard-link creation
    is denied.  POSIX rename may replace an existing target, so those platforms
    keep the hard-link publication used by the original no-replace contract.
    """
    if os.name == "nt":
        temp_path.rename(final_path)
        return
    os.link(temp_path, final_path)


def _run_one(record: dict[str, Any], work: Path, schema: dict[str, Any]) -> dict[str, Any]:
    # 계획은 자식 프로세스 밖(부모)에서 만들므로 측정 시간에 넣지 않는다.
    try:
        plan = QueryPlanner(_files()["00"]).plan(record.get("question", ""), record.get("query_id")).to_dict()
    except Exception as exc:
        return error_item(record, {}, "other_error", f"query plan failed: {exc}")
    return run_child(record, work, schema, plan)


def _git(*args: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(ROOT), *args], capture_output=True, text=True, encoding="utf-8", timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout if proc.returncode == 0 else None


def _code_sha256() -> str:
    # 하위 패키지(query/tools 등)와 .py가 아닌 파일(core/prompts 등)까지 넣는다. 바이트코드 캐시는 뺀다
    paths = [
        path
        for root in CODE_ROOTS
        for path in sorted(root.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    ]
    return hashlib.sha256(b"".join(_sha256(path).encode() for path in paths)).hexdigest()


def _versions(input_path: Path) -> dict[str, Any]:
    """Versions of everything a run depends on. Taken before and after the run."""
    commit = _git("rev-parse", "HEAD")
    status = _git("status", "--porcelain")
    diff = _git("diff", "HEAD", "--binary")
    worktree = None if status is None or diff is None else hashlib.sha256((status + diff).encode()).hexdigest()
    files = sorted(_files().items())
    return {
        "git_commit": commit.strip() if commit else None,
        "git_dirty": None if status is None else bool(status.strip()),
        "git_worktree_sha256": worktree,
        "code_sha256": _code_sha256(),
        "data_sha256": hashlib.sha256(b"".join(_sha256(path).encode() for _, path in files)).hexdigest(),
        "input_sha256": _sha256(input_path),
        "schema_sha256": _sha256(schema_path()),
    }


def _run_environment(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Versions at the start, and whether any changed while the items ran.

    A change means the items ran on mixed versions, so the report must not be read
    as a single-version result.  Models here are requested settings, not proof of use.
    """
    settings = llm_settings()
    changed = sorted(key for key in before if before[key] != after.get(key))
    return {
        **{key: before[key] for key in ("git_commit", "git_dirty", "git_worktree_sha256", "schema_sha256")},
        "single_version": not changed,
        "changed_during_run": changed,
        "time_limit_s": TIME_LIMIT_S,
        "requested_llm_models": {
            "default": settings.model or None,
            **{role: settings.role_models.get(role) or None for role in ROLES},
        },
    }


def _recorded_models(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Count ``meta.model`` as written in answers; a missing value is not turned into "none"."""
    by_model: dict[str, int] = {}
    unrecorded = no_answer = 0
    for item in items:
        if not (item.get("answer_file") or {}).get("parsed"):
            no_answer += 1
        elif item.get("recorded_model") is None:
            unrecorded += 1
        else:
            by_model[item["recorded_model"]] = by_model.get(item["recorded_model"], 0) + 1
    return {"by_model": dict(sorted(by_model.items())), "unrecorded": unrecorded, "no_answer": no_answer}


def _collect_logs(temp: Path, records: list[dict[str, Any]]) -> bytes:
    """문항별 임시 출력의 `logs/run.jsonl`을 입력 순서로 잇는다. 시간 초과로 죽은 문항은 줄이 없다."""
    return b"".join(
        path.read_bytes()
        for record in records
        for path in sorted(temp.glob(f"**/outputs/{record['query_id']}/logs/run.jsonl"))
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", help="공개 질문 JSONL (기본: 제공 데이터 폴더의 05_questions*.jsonl)")
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    input_path = Path(args.input) if args.input else public_questions_path()
    report_path = Path(args.report)
    try:
        records = [json.loads(line) for line in input_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        parser.error(f"invalid public JSONL: {exc}")
    if (
        len(records) != 20
        or any(not isinstance(record, dict) for record in records)
        or len({record.get("query_id") for record in records}) != 20
        or len({record.get("question") for record in records}) != 20
        or any(
            set(record) != {"query_id", "question"}
            or not isinstance(record.get("query_id"), str)
            or not isinstance(record.get("question"), str)
            for record in records
        )
    ):
        parser.error("public input must contain exactly 20 unique query_id/question records")
    before = _versions(input_path)  # 문항 실행 전 버전. 끝난 뒤 다시 재서 바뀌었는지 남긴다
    started_at = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    with tempfile.TemporaryDirectory(prefix="watt-public-") as temp:
        schema = _schema()
        items = []
        for record in records:
            # Item failures are isolated so every runtime input is attempted.
            try:
                items.append(_run_one(record, Path(temp), schema))
            except Exception as exc:
                items.append(error_item(record, {}, "other_error", str(exc)))
        run_log = _collect_logs(Path(temp), records)
    after = _versions(input_path)
    counts = {key: 0 for key in ("answered", "partial", "refused", *ERROR_KEYS)}
    for item in items:
        key = item["status"] if item["outcome"] == "answer" else item["error_code"]
        counts[key if key in counts else "other_error"] += 1
    report: dict[str, Any] = {
        "generator_id": GENERATOR_ID,
        "report_version": REPORT_VERSION,
        "report_sha256": None,
        "semantic_digest": _digest_items(items),
        "run_id": str(uuid.uuid4()),
        "started_at": started_at,
        "finished_at": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "completed": (
            len(records) == 20
            and len(items) == 20
            and sum(counts[k] for k in TERMINAL_STATUSES) == 20
            and all(item.get("terminal_status") in TERMINAL_STATUSES for item in items)
            and all(counts[key] == 0 for key in ERROR_KEYS)
        ),
        "input_path": str(input_path),
        "input_sha256": before["input_sha256"],
        "data_sha256": before["data_sha256"],
        "code_sha256": before["code_sha256"],
        "run_environment": _run_environment(before, after),
        "recorded_models": _recorded_models(items),
        "total": len(records),
        "attempted": len(items),
        "counts": counts,
        "answer_comparison": "unverified_no_gold",
        "items": items,
        "leakage_audit": audit_generation_sources(ROOT, records),
    }
    unsigned = dict(report)
    unsigned.pop("report_sha256", None)
    report["report_sha256"] = hashlib.sha256(_canonical(unsigned)).hexdigest()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{report_path.name}.", suffix=".tmp", dir=report_path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        _publish_no_replace(Path(temp_name), report_path)
        try:
            report_path.with_suffix(".run.jsonl").write_bytes(
                run_log
            )  # 제출 로그와 같은 형식(리포트 해시에 넣지 않는다)
        except OSError as exc:
            print(f"cannot write run log: {exc}", file=sys.stderr)
    except FileExistsError:
        return 4
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
    return 0 if report["completed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
