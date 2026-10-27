"""DEC-20261026-06 3-B(관리자 사전 생성·적재 계정 소유) 격리 PostgreSQL 16 검증. 외부 DB 주소를 받지 않는다.

필요: postgres:16 이미지, docker 권한, psycopg 3가 있는 Python(DB 계약 테스트용 --db-python).
이 실행이 만든 고유 이름의 임시 컨테이너만 지운다. 저장소 파일은 바꾸지 않는다.

  python tests/integration/verify_3b_load.py --repo . --provided '<원본 00~04>' \
      --metadata data/evidence/results --db-python <psycopg Python> --output <새 결과 폴더>

--metadata는 이 검증기의 근거 폴더 인자다(값은 data/evidence/results). ETL에는 기존 인자 --evidence로,
DB 계약 테스트에는 기존 환경변수 EVIDENCE_RESULTS로 같은 폴더를 넘긴다.
검사마다 실행 계정과 종류(success: 정상 성공 / expected_failure: 예상한 실패를 확인)를 기록한다.
합성 REVIEWED는 이 임시 DB 안의 시험용 값이며 실제 품질 승인이 아니다.
"""

import argparse
import json
import os
import secrets
import subprocess
import sys
import time
import uuid
from pathlib import Path

LOADER, APP, READONLY = "watt_loader", "watt_app", "watt_readonly"
DATA_SCHEMAS = ("pipeline", "provided", "metadata", "monitoring")
# ETL 근거 입력 인자와 DB 테스트 근거 폴더 환경변수. 기존 이름을 유지한다(값은 data/evidence/results 폴더).
ETL_RESULTS_FLAG = "--evidence"
RESULTS_ENV = "EVIDENCE_RESULTS"
ZERO_ROW_MARK = "-- 0행이어야 함:"


def zero_row_queries(sql_text):
    """verify.sql에서 '0행이어야 함' 주석 바로 아래 쿼리를 (설명, 쿼리)로 꺼낸다. 블록은 빈 줄로 나뉜다."""
    found = []
    for block in sql_text.split("\n\n"):
        lines = block.strip().splitlines()
        if lines and lines[0].startswith(ZERO_ROW_MARK):
            found.append((lines[0][len(ZERO_ROW_MARK) :].strip(), "\n".join(lines[1:]).strip().rstrip(";")))
    return found


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("repo", "provided", "metadata", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--db-python", required=True, help="psycopg 3가 있는 Python(DB 계약 테스트용)")
    a = p.parse_args()
    repo, out = a.repo.resolve(), a.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    container = "watt-3b-check-" + uuid.uuid4().hex[:12]
    pw = secrets.token_hex(20)
    report = {"container": container, "checks": [], "db_execution": "RUNNING", "credential_values_recorded": False}

    def save():
        (out / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def call(args, **kw):
        proc = subprocess.run(args, capture_output=True, text=True, **kw)
        proc.stdout, proc.stderr = proc.stdout.replace(pw, "[redacted]"), proc.stderr.replace(pw, "[redacted]")
        return proc

    def psql(db, user, text=None, file=None, variables=()):
        args = ["docker", "exec", "-i", container, "psql", "-X", "-At", "-v", "ON_ERROR_STOP=1", "-U", user, "-d", db]
        for k, v in variables:
            args += ["-v", f"{k}={v}"]
        if file:
            args += ["-f", file]
        return call(args, input=text)

    def q(db, statement, user="postgres"):
        proc = psql(db, user, statement)
        if proc.returncode:
            raise RuntimeError(f"{user}@{db}: {statement[:80]}: {proc.stderr}")
        return proc.stdout.strip()

    def check(name, kind, account, ok, detail=""):
        report["checks"].append(
            {"name": name, "kind": kind, "account": account, "ok": bool(ok), "detail": detail[-600:]}
        )
        save()
        print(("PASS " if ok else "FAIL ") + f"[{kind}] [{account}] {name}", flush=True)
        if not ok:
            raise SystemExit(f"검사 실패: {name}\n{detail}")

    def fresh_db(name, prepare=True, public_temp=False):
        q("postgres", f"CREATE DATABASE {name}")
        q(
            name,
            f"REVOKE ALL ON DATABASE {name} FROM PUBLIC; GRANT CONNECT ON DATABASE {name} TO {APP}, {READONLY};"
            + ("" if not public_temp else f" GRANT TEMP ON DATABASE {name} TO PUBLIC;"),
        )
        if prepare:
            proc = psql(
                name, "postgres", file="/work/admin/prepare_data_schemas.sql", variables=[("loader_role", LOADER)]
            )
            if proc.returncode:
                raise RuntimeError(proc.stdout + proc.stderr)
        return name

    def snapshot(db):
        parts = [
            "(SELECT count(*) FROM pipeline.loads)",
            "(SELECT count(*) FROM pipeline.active_load)",
            "(SELECT string_agg(load_id||':'||status||':'||upstream_quality, ',' ORDER BY load_id) FROM pipeline.loads)",
        ]
        for t in tables:
            parts.append(
                f"(SELECT count(*)||'/'||coalesce(md5(string_agg(row_key||row_hash||md5(raw_record::text), ',' ORDER BY row_key)),'') FROM {t})"
            )
        return q(db, "SELECT " + "||'|'||".join(parts))

    def no_data_tables(db):
        return (
            q(
                db,
                "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                f"WHERE n.nspname IN {DATA_SCHEMAS} AND c.relkind='r'",
            )
            == "0"
        )

    try:
        # ---------- ETL SQL 생성(오프라인) ----------
        etl = {}
        for mode in ("create", "precreated"):
            d = out / ("etl-" + mode)
            proc = call(
                [
                    sys.executable,
                    str(repo / "data/db/etl.py"),
                    "--provided",
                    str(a.provided),
                    ETL_RESULTS_FLAG,
                    str(a.metadata.resolve()),
                    "--output",
                    str(d),
                    "--emit-sql",
                    "--schema-mode",
                    mode,
                ]
            )
            if proc.returncode:
                raise RuntimeError(proc.stderr)
            etl[mode] = json.loads((d / "validation.json").read_text(encoding="utf-8"))
        lid = etl["precreated"]["load_id"]
        report["load_id"] = lid
        report["etl_version"] = etl["precreated"]["etl_version"]
        report["rows"] = etl["precreated"]["rows"]
        tables = sorted(etl["precreated"]["rows"])
        check(
            "두 모드의 load_id가 같다(스키마 모드는 적재 내용이 아님)",
            "success",
            "offline",
            etl["create"]["load_id"] == lid,
            lid,
        )
        pre_sql = (out / "etl-precreated/load.sql").read_text(encoding="utf-8")
        check("사전 생성 모드 load.sql에 CREATE SCHEMA가 없다", "success", "offline", "CREATE SCHEMA" not in pre_sql)

        # ---------- 임시 PostgreSQL 16 ----------
        proc = call(
            [
                "docker",
                "run",
                "-d",
                "--rm",
                "--name",
                container,
                "-e",
                "POSTGRES_PASSWORD=" + pw,
                "-p",
                "127.0.0.1::5432",
                "postgres:16",
            ]
        )
        if proc.returncode:
            raise RuntimeError(proc.stderr)
        for _ in range(90):
            if call(["docker", "exec", container, "pg_isready", "-U", "postgres", "-q"]).returncode == 0:
                break
            time.sleep(1)
        time.sleep(2)
        port = call(["docker", "port", container, "5432/tcp"]).stdout.strip().split(":")[-1]
        report["server_version"] = q("postgres", "SELECT version()")
        call(["docker", "exec", container, "mkdir", "-p", "/work"])
        for src, dst in [
            (repo / "data/db/admin", "/work/admin"),
            (out / "etl-create", "/work/create"),
            (out / "etl-precreated", "/work/pre"),
            (repo / "data/db/activate.sql", "/work/activate.sql"),
            (repo / "data/db/verify.sql", "/work/verify.sql"),
        ]:
            if call(["docker", "cp", str(src), f"{container}:{dst}"]).returncode:
                raise RuntimeError(f"docker cp {src}")
        q(
            "postgres",
            "".join(
                f"CREATE ROLE {r} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{pw}';"
                for r in (LOADER, APP, READONLY)
            ),
        )

        # ---------- 1. 관리자 준비 + 제한 loader 최초 적재 ----------
        db = fresh_db("v3b_main")
        rights = q(
            db,
            "SELECT rolsuper||'|'||rolcreatedb||'|'||rolcreaterole||'|'"
            "||has_database_privilege(current_user,current_database(),'CREATE')||'|'"
            "||has_database_privilege(current_user,current_database(),'CONNECT')||'|'"
            "||has_database_privilege(current_user,current_database(),'TEMP') FROM pg_roles WHERE rolname=current_user",
            LOADER,
        )
        report["loader_rights"] = dict(
            zip(["superuser", "createdb", "createrole", "db_create", "db_connect", "db_temp"], rights.split("|"))
        )
        check(
            "적재 계정: NOSUPERUSER·NOCREATEDB·NOCREATEROLE, DB CREATE=false, CONNECT·TEMP=true",
            "success",
            LOADER,
            rights == "false|false|false|false|true|true",
            rights,
        )
        owners = q(
            db,
            f"SELECT string_agg(nspname||'='||pg_get_userbyid(nspowner), ',' ORDER BY nspname) FROM pg_namespace WHERE nspname IN {DATA_SCHEMAS}",
        )
        check(
            "관리자 준비 SQL: 데이터 스키마 4개가 적재 계정 소유",
            "success",
            "postgres(관리자)",
            owners == ",".join(f"{s}={LOADER}" for s in sorted(DATA_SCHEMAS)),
            owners,
        )
        proc = psql(db, "postgres", file="/work/admin/prepare_data_schemas.sql", variables=[("loader_role", LOADER)])
        check(
            "관리자 준비 SQL 재실행: 변경 없이 통과", "success", "postgres(관리자)", proc.returncode == 0, proc.stderr
        )
        proc = psql(db, "postgres", file="/work/admin/grant_data_read.sql")
        check("관리자 읽기 권한 SQL 적용", "success", "postgres(관리자)", proc.returncode == 0, proc.stderr)
        proc = psql(db, LOADER, "CREATE SCHEMA IF NOT EXISTS pipeline;")
        check(
            "이미 있는 자기 소유 스키마에도 CREATE SCHEMA IF NOT EXISTS는 DB CREATE를 요구",
            "expected_failure",
            LOADER,
            proc.returncode == 3 and "permission denied for database" in proc.stderr,
            proc.stderr,
        )
        proc = psql(db, LOADER, file="/work/create/load.sql")
        check(
            "create 모드 load.sql은 DB CREATE 없는 loader에서 거부·롤백",
            "expected_failure",
            LOADER,
            proc.returncode == 3 and "permission denied for database" in proc.stderr and no_data_tables(db),
            proc.stderr,
        )
        proc = psql(db, LOADER, file="/work/pre/precheck.sql")
        check(
            "사전 점검 SQL 통과(읽기 전용)",
            "success",
            LOADER,
            proc.returncode == 0 and "precheck OK" in proc.stdout,
            proc.stdout + proc.stderr,
        )
        proc = psql(db, LOADER, file="/work/pre/load.sql")
        check("precreated 모드 최초 적재", "success", LOADER, proc.returncode == 0, proc.stderr)
        first = snapshot(db)
        status = q(db, f"SELECT status||'|'||upstream_quality FROM pipeline.loads WHERE load_id='{lid}'")
        check(
            "적재 직후 VALIDATED·UNREVIEWED, 서비스 포인터 없음",
            "success",
            LOADER,
            status == "VALIDATED|UNREVIEWED" and first.split("|")[1] == "0",
            status,
        )
        counts = {t: int(q(db, f"SELECT count(*) FROM {t} WHERE load_id='{lid}'")) for t in tables}
        check("표별 행 수 = validation.json rows", "success", LOADER, counts == report["rows"], json.dumps(counts))

        # ---------- 적재 확인(verify.sql, 조회 계정) ----------
        # 읽기 권한은 적재 전에 준 기본 권한(FOR ROLE 적재 계정)으로 생긴다. 조회 계정으로 verify.sql 전체를 실행한다.
        ebid = etl["precreated"]["evidence_build_id"]
        proc = psql(db, READONLY, file="/work/verify.sql", variables=[("load_id", lid)])
        head = proc.stdout.splitlines()[0] if proc.stdout else ""
        check(
            "verify.sql(조회 계정) 실행: 적재 행 VALIDATED·UNREVIEWED, evidence_build_id 일치",
            "success",
            READONLY,
            proc.returncode == 0 and head == f"{lid}|{ebid}|VALIDATED|UNREVIEWED",
            head + proc.stderr,
        )
        zero = zero_row_queries((repo / "data/db/verify.sql").read_text(encoding="utf-8"))
        got = {}
        for label, stmt in zero:
            stmt = stmt.replace(":'load_id'", f"'{lid}'")
            got[label] = q(db, f"SELECT count(*) FROM ({stmt}) x", READONLY)
        report["verify_zero_row_queries"] = got
        check(
            'verify.sql "0행이어야 함" 쿼리 4개 모두 0행',
            "success",
            READONLY,
            len(zero) == 4 and all(v == "0" for v in got.values()),
            json.dumps(got, ensure_ascii=False),
        )

        # ---------- 2. 같은 load_id 재적재 ----------
        proc = psql(db, LOADER, file="/work/pre/load.sql")
        check(
            "같은 load_id 재적재: 행 수·내용(행 해시·원문) 불변",
            "success",
            LOADER,
            proc.returncode == 0 and snapshot(db) == first,
            proc.stderr,
        )

        # ---------- 소유권 ----------
        owners = q(
            db,
            "SELECT string_agg(DISTINCT pg_get_userbyid(c.relowner), ',') FROM pg_class c "
            f"JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname IN {DATA_SCHEMAS} AND c.relkind IN ('r','i')",
        )
        check("데이터 표·인덱스 소유자 = 적재 계정", "success", LOADER, owners == LOADER, owners)

        # ---------- 4. 파일↔DB 계약(검토 표시 전, 조회 계정) ----------
        env = dict(
            os.environ,
            DATABASE_URL=f"postgresql://{APP}:{pw}@127.0.0.1:{port}/{db}",
            LOAD_ID=lid,
            WATT_POC_INPUT=str(a.provided),
        )
        env[RESULTS_ENV] = str(a.metadata.resolve())
        proc = call(
            [
                a.db_python,
                "-m",
                "unittest",
                "discover",
                "-s",
                str(repo / "data" / "db"),
                "-p",
                "test_db_contract.py",
                "-v",
            ],
            env=env,
            cwd=str(repo),
        )
        (out / "contract.txt").write_text(proc.stdout + proc.stderr, encoding="utf-8")
        ran = [l for l in proc.stderr.splitlines() if l.startswith("Ran ")]
        report["contract"] = {
            "ran": ran[-1] if ran else None,
            "skipped": proc.stderr.count("skipped"),
            "exit": proc.returncode,
        }
        check(
            "파일↔DB 계약 테스트(watt_app 계정) 통과, skip 0",
            "success",
            APP,
            proc.returncode == 0 and ran and ran[-1].startswith("Ran ") and "skipped" not in proc.stderr,
            (ran[-1] if ran else "") + proc.stderr[-300:],
        )

        # ---------- 6. 조회 계정 ----------
        for user in (APP, READONLY):
            check(
                f"{user}: 데이터 SELECT 성공",
                "success",
                user,
                q(db, f"SELECT count(*) FROM provided.generation_daily WHERE load_id='{lid}'", user)
                == str(report["rows"]["provided.generation_daily"]),
            )
            for stmt in [
                "INSERT INTO pipeline.active_load VALUES ('service', 'x')",
                "UPDATE provided.generation_daily SET row_hash=row_hash WHERE false",
                "DELETE FROM monitoring.alerts WHERE false",
                "TRUNCATE pipeline.active_load",
                "CREATE TABLE provided.forbidden(x int)",
                "CREATE TABLE public.forbidden(x int)",
                "CREATE SCHEMA forbidden",
                "ALTER TABLE pipeline.loads ADD COLUMN x int",
                "DROP TABLE monitoring.alert_dates",
            ]:
                proc = psql(db, user, stmt + ";")
                check(
                    f"{user}: 거부 — {stmt[:40]}",
                    "expected_failure",
                    user,
                    proc.returncode != 0
                    and (
                        "permission denied" in proc.stderr
                        or "must be owner" in proc.stderr
                        or "read-only transaction" in proc.stderr
                    ),
                    proc.stderr,
                )

        # ---------- 7. 기본 권한(실제 생성 역할 watt_loader) ----------
        acl = q(
            db,
            "SELECT string_agg(DISTINCT pg_get_userbyid(defaclrole)||':'||n.nspname, ',' ORDER BY pg_get_userbyid(defaclrole)||':'||n.nspname) "
            "FROM pg_default_acl d JOIN pg_namespace n ON n.oid=d.defaclnamespace",
        )
        check(
            "기본 권한이 FOR ROLE 적재 계정으로 데이터 스키마 4개에 걸림",
            "success",
            "postgres(관리자)",
            acl == ",".join(f"{LOADER}:{s}" for s in sorted(DATA_SCHEMAS)),
            acl,
        )
        q(db, "CREATE TABLE provided.future_probe(x int); INSERT INTO provided.future_probe VALUES (1);", LOADER)
        check(
            "적재 계정이 나중에 만든 표도 조회 계정이 읽음",
            "success",
            READONLY,
            q(db, "SELECT count(*) FROM provided.future_probe", READONLY) == "1",
        )
        q(db, "DROP TABLE provided.future_probe;", LOADER)

        # ---------- 8·9. 활성화 ----------
        act = lambda d, user=LOADER: psql(d, user, f"\\set load_id {lid}\n\\ir /work/activate.sql\n")
        proc = act(db)
        check(
            "미검토 활성화 거부, 포인터 없음",
            "expected_failure",
            LOADER,
            proc.returncode == 3 and "검토 완료한 적재ID" in proc.stderr and snapshot(db).split("|")[1] == "0",
            proc.stderr,
        )
        # 합성 검토 표시: 이 임시 DB의 시험용 값이며 실제 승인이 아니다.
        q(db, f"UPDATE pipeline.loads SET upstream_quality='REVIEWED' WHERE load_id='{lid}';", LOADER)
        q(db, f"REVOKE TEMP ON DATABASE {db} FROM {LOADER};")
        proc = psql(db, LOADER, file="/work/pre/precheck.sql")
        check(
            "TEMP 회수 뒤 사전 점검 실패",
            "expected_failure",
            LOADER,
            proc.returncode == 3 and "TEMP" in proc.stderr,
            proc.stderr,
        )
        proc = act(db)
        check(
            "TEMP 회수 뒤 활성화 실패, 포인터 없음",
            "expected_failure",
            LOADER,
            proc.returncode == 3 and "permission denied" in proc.stderr and snapshot(db).split("|")[1] == "0",
            proc.stderr,
        )
        proc = psql(db, LOADER, file="/work/pre/load.sql")
        check(
            "TEMP 회수 뒤 적재 실패(사전 확인에서 중단), 데이터 불변",
            "expected_failure",
            LOADER,
            proc.returncode == 3 and "TEMP" in proc.stderr and snapshot(db).split("|")[3:] == first.split("|")[3:],
            proc.stderr,
        )
        q(db, f"GRANT TEMP ON DATABASE {db} TO {LOADER};")
        proc = act(db)
        check(
            "합성 검토 뒤 최초 활성화",
            "success",
            LOADER,
            proc.returncode == 0 and q(db, "SELECT load_id FROM pipeline.active_load WHERE slot='service'") == lid,
            proc.stderr,
        )
        proc = act(db)
        check(
            "같은 적재 재활성화",
            "success",
            LOADER,
            proc.returncode == 0
            and q(db, "SELECT count(*)||':'||max(load_id) FROM pipeline.active_load") == "1:" + lid,
            proc.stderr,
        )

        # ---------- 3. 스키마 누락·소유권 불일치 ----------
        bad = fresh_db("v3b_missing", prepare=False)
        q(bad, f"GRANT CONNECT, TEMP ON DATABASE v3b_missing TO {LOADER};")
        for label, f in [("사전 점검", "/work/pre/precheck.sql"), ("적재", "/work/pre/load.sql")]:
            proc = psql(bad, LOADER, file=f)
            check(
                f"스키마 누락: {label} 중단, 스키마·표 생성 없음",
                "expected_failure",
                LOADER,
                proc.returncode == 3
                and "데이터 스키마가 없습니다" in proc.stderr
                and no_data_tables(bad)
                and q(bad, f"SELECT count(*) FROM pg_namespace WHERE nspname IN {DATA_SCHEMAS}") == "0",
                proc.stderr,
            )
        wrong = fresh_db("v3b_owner", prepare=False)
        q(
            wrong,
            f"GRANT CONNECT, TEMP ON DATABASE v3b_owner TO {LOADER};"
            + "".join(f"CREATE SCHEMA {s};" for s in DATA_SCHEMAS)
            + f" GRANT USAGE, CREATE ON SCHEMA {', '.join(DATA_SCHEMAS)} TO {LOADER};",
        )
        for label, f in [("사전 점검", "/work/pre/precheck.sql"), ("적재", "/work/pre/load.sql")]:
            proc = psql(wrong, LOADER, file=f)
            check(
                f"스키마 소유자 불일치(관리자 소유): {label} 중단, 표 생성 없음",
                "expected_failure",
                LOADER,
                proc.returncode == 3 and "스키마 소유자가 적재 계정" in proc.stderr and no_data_tables(wrong),
                proc.stderr,
            )
        proc = psql(wrong, "postgres", file="/work/admin/prepare_data_schemas.sql", variables=[("loader_role", LOADER)])
        owners_after = q(
            wrong,
            f"SELECT string_agg(DISTINCT pg_get_userbyid(nspowner), ',') FROM pg_namespace WHERE nspname IN {DATA_SCHEMAS}",
        )
        check(
            "관리자 준비 SQL도 소유자 불일치에서 중단, 소유권 자동 변경 없음",
            "expected_failure",
            "postgres(관리자)",
            proc.returncode == 3 and "소유권을 자동으로 바꾸지 않습니다" in proc.stderr and owners_after == "postgres",
            proc.stderr,
        )
        objdb = fresh_db("v3b_object")
        q(objdb, "CREATE TABLE pipeline.loads(load_id text PRIMARY KEY);")
        for label, f in [("사전 점검", "/work/pre/precheck.sql"), ("적재", "/work/pre/load.sql")]:
            proc = psql(objdb, LOADER, file=f)
            check(
                f"적재 계정 소유가 아닌 기존 표: {label} 중단",
                "expected_failure",
                LOADER,
                proc.returncode == 3 and "소유가 아닌 객체" in proc.stderr,
                proc.stderr,
            )
        q("postgres", f"GRANT CREATE ON DATABASE v3b_main TO {LOADER};")
        proc = psql(
            "v3b_main", "postgres", file="/work/admin/prepare_data_schemas.sql", variables=[("loader_role", LOADER)]
        )
        check(
            "관리자 준비 SQL: 적재 계정에 DB CREATE가 있으면 중단",
            "expected_failure",
            "postgres(관리자)",
            proc.returncode == 3 and "DB v3b_main CREATE" in proc.stderr,
            proc.stderr,
        )
        q("postgres", f"REVOKE CREATE ON DATABASE v3b_main FROM {LOADER};")

        # ---------- 로컬 초기화(create 모드) 보존 ----------
        local = fresh_db("v3b_local_create", prepare=False)
        proc = psql(local, "postgres", file="/work/create/load.sql")
        check(
            "create 모드: 관리자(초기화 권한)로 빈 DB에 기존 방식 적재",
            "success",
            "postgres(관리자)",
            proc.returncode == 0
            and q(local, f"SELECT status FROM pipeline.loads WHERE load_id='{lid}'") == "VALIDATED",
            proc.stderr,
        )

        report["db_execution"] = "DONE"
        report["all_passed"] = all(c["ok"] for c in report["checks"])
        report["counts"] = {k: sum(c["kind"] == k for c in report["checks"]) for k in ("success", "expected_failure")}
    finally:
        proc = call(["docker", "rm", "-f", container])
        report["cleanup_exit"] = proc.returncode
        save()


if __name__ == "__main__":
    main()
