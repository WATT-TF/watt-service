"""WATT immutable-bundle ETL. Standard library only; SQL is applied by psql.

식별자
  load_id            이 적재 묶음의 ID(입력 파일 해시 + 매핑 + ETL 코드 해시). pipeline.loads의 기본 키.
  evidence_build_id  근거표 생성 ID(EVIDENCE/results/build_info.json의 build_id). 서버 응답의 build_id와 같은 값.

적재를 중단하는 불일치(검증 실패 시 SQL을 만들지 않음)
  - 제공 00·01 SHA-256 ≠ build_info.inputs(근거표를 만들 때 쓴 00·01)
  - alerts.json·gen_evidence_daily.jsonl의 build_id ≠ build_info.build_id
  - build_info 건수·누락 날짜 ≠ 실제 근거 파일
  - 근거의 제공 상태·발전량·원본값·용량 ≠ 01
  - 알림 해당일자가 정렬·중복·개수·기간 조건을 어기거나 근거에 없음
"""

import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERSION = "watt-pg-v2"
PROVIDED_HASHED = ("00_설비마스터.csv", "01_보령태양광_발전량_일별.csv")
# 데이터 영역 스키마. mapping.json의 표와 pipeline 표가 모두 이 안에 있어야 한다(load_inputs에서 확인).
DATA_SCHEMAS = ("pipeline", "provided", "metadata", "monitoring")
# create: 로컬·임시 DB 초기화용. load.sql이 CREATE SCHEMA IF NOT EXISTS를 실행한다(DB CREATE 권한 필요).
# precreated: 관리자가 스키마를 적재 계정 소유로 미리 만든 DB(DEC-20261026-06 3-B). CREATE SCHEMA를 출력하지 않고,
#   적재 전에 스키마 존재·소유권·TEMP 권한을 확인해 어긋나면 아무것도 만들지 않고 중단한다.
SCHEMA_MODES = ("create", "precreated")


def canonical(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(x):
    return hashlib.sha256(x if isinstance(x, bytes) else x.encode()).hexdigest()


def ident(x):
    return '"' + x.replace('"', '""') + '"'


def table(x):
    return ".".join(ident(p) for p in x.split("."))


def literal(x):
    if x is None:
        return "NULL"
    if isinstance(x, (Decimal, int)):
        return str(x)
    return "'" + str(x).replace("'", "''") + "'"


def convert(value, kind):
    """CSV 문자열 → 자료형. 빈 문자열·공백은 NULL."""
    if value is None:
        raise ValueError("CSV 열 개수 부족")
    if value.strip() == "":
        return None
    if "\x00" in value:
        raise ValueError("NUL 문자는 허용하지 않음")
    if kind == "text":
        return value
    s = value.strip()
    if kind == "date":
        return date.fromisoformat(s).isoformat()
    if kind == "integer":
        if not re.fullmatch(r"[+-]?\d+", s):
            raise ValueError("정수가 아님: " + s)
        return int(s)
    n = Decimal(s)
    if not n.is_finite():
        raise ValueError("유한 숫자가 아님: " + s)
    return n


def convert_json(value, kind):
    """JSON 값(소수는 Decimal로 읽음) → 자료형. JSON null만 NULL."""
    if value is None:
        return None
    if kind == "text":
        if not isinstance(value, str):
            raise ValueError(f"문자열이 아님: {value!r}")
        if "\x00" in value:
            raise ValueError("NUL 문자는 허용하지 않음")
        return value
    if kind == "date":
        if not isinstance(value, str):
            raise ValueError(f"날짜 문자열이 아님: {value!r}")
        return date.fromisoformat(value).isoformat()
    if isinstance(value, bool):
        raise ValueError(f"숫자가 아님: {value!r}")
    if kind == "integer":
        if not isinstance(value, int):
            raise ValueError(f"정수가 아님: {value!r}")
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, Decimal) and value.is_finite():
        return value
    raise ValueError(f"숫자가 아님: {value!r}")


def pick(obj, path):
    for part in path.split("."):
        if not isinstance(obj, dict) or part not in obj:
            raise KeyError(path)
        obj = obj[part]
    return obj


def read_csv_spec(spec, f, blob):
    reader = csv.DictReader(io.StringIO(blob.decode("utf-8-sig")))
    if reader.fieldnames != spec["input_headers"]:
        raise ValueError(f"{f.name}: 헤더 불일치")
    records, seen, stats = [], set(), Counter()
    for index, raw in enumerate(reader, 2):
        if None in raw:
            raise ValueError(f"{f.name}:{index}: 초과 열")
        values = {c: convert(raw[c], t) for c, t in spec["columns"].items()}
        key = [raw[k] for k in spec["keys"]]
        if spec["table"] != "metadata.capacity_history" and any(not k.strip() for k in key):
            raise ValueError(f"{f.name}:{index}: 필수 키 결측")
        keyhash = digest(canonical(key))
        if keyhash in seen:
            raise ValueError(f"{f.name}:{index}: 중복 키 {key}")
        seen.add(keyhash)
        for c, v in raw.items():
            if v is None:
                raise ValueError(f"{f.name}:{index}: 열 누락")
            if v == "":
                stats["empty_string_cells"] += 1
            elif v.strip() == "":
                stats["whitespace_cells"] += 1
            if spec["columns"].get(c) in ("numeric", "integer") and values[c] == 0:
                stats["numeric_zero_cells"] += 1
        records.append((keyhash, values, raw))
    return records, stats


def read_json_spec(spec, f, blob):
    """jsonl(한 줄 한 객체) 또는 json_array. raw_record는 원래 JSON 객체 그대로 보존한다."""
    text = blob.decode("utf-8")
    if spec["format"] == "jsonl":
        lines = [x for x in text.splitlines() if x.strip()]
        exact = [json.loads(x, parse_float=Decimal) for x in lines]
        plain = [json.loads(x) for x in lines]
    else:
        exact, plain = json.loads(text, parse_float=Decimal), json.loads(text)
        if not isinstance(exact, list):
            raise ValueError(f"{f.name}: JSON 배열이 아님")
    records, seen, stats = [], set(), Counter()
    for pos, (obj, raw) in enumerate(zip(exact, plain), 1):
        where = f"{f.name}:{pos}"
        if not isinstance(obj, dict):
            raise ValueError(f"{where}: 객체가 아님")
        lack = [k for k in spec["required_fields"] if k not in obj]
        if lack:
            raise ValueError(f"{where}: 필수 필드 없음 {lack}")
        values = {}
        for col, (path, kind) in spec["columns"].items():
            src = pos if path == "#position" else pick(obj, path)
            try:
                values[col] = convert_json(src, kind)
            except ValueError as e:
                raise ValueError(f"{where}: {col} {e}")
        key = [str(values[k]) for k in spec["keys"]]
        if any(values[k] is None for k in spec["keys"]):
            raise ValueError(f"{where}: 필수 키 결측")
        keyhash = digest(canonical(key))
        if keyhash in seen:
            raise ValueError(f"{where}: 중복 키 {key}")
        seen.add(keyhash)
        stats["null_typed_cells"] += sum(v is None for v in values.values())
        records.append((keyhash, values, raw))
    return records, stats


def validate(datasets, info, manifest):
    """근거 묶음과 제공 데이터의 일치 확인. 하나라도 어긋나면 ValueError로 중단."""
    checks = []
    by = {s["table"]: r for s, r in datasets}
    ebid = info.get("build_id")
    if not ebid:
        raise ValueError("build_info.json에 build_id(evidence_build_id) 없음")
    inputs = info.get("inputs") or {}
    sha = {m["file"]: m["sha256"] for m in manifest}
    for name in PROVIDED_HASHED:
        if name not in inputs:
            raise ValueError(f"build_info.inputs에 {name} 해시 없음 — 근거표를 다시 생성해야 함")
        if inputs[name]["sha256"] != sha[name]:
            raise ValueError(
                f"제공 {name} 해시가 근거 생성({ebid}) 때와 다름 — 같은 입력으로 근거표를 다시 생성해야 함"
            )
    checks.append("provided_00_01_sha256_matches_evidence_inputs")
    for t in ("metadata.gen_evidence_daily", "monitoring.alerts"):
        bad = {v["evidence_build_id"] for _, v, _ in by[t]} - {ebid}
        if bad:
            raise ValueError(f"{t}의 build_id {sorted(bad)} ≠ build_info {ebid}")
    checks.append("evidence_build_id_consistent")
    for field, t in [
        ("facility_crosswalk_rows", "metadata.facility_crosswalk"),
        ("gen_evidence_daily_rows", "metadata.gen_evidence_daily"),
        ("capacity_history_rows", "metadata.capacity_history"),
    ]:
        if info.get(field) != len(by[t]):
            raise ValueError("build_info 건수 불일치: " + field)
    alerts = by["monitoring.alerts"]
    if dict(Counter(v["유형코드"] for _, v, _ in alerts)) != info.get("alerts"):
        raise ValueError("알림 건수 불일치")
    checks.append("build_info_counts")
    master = {v["설비ID"] for _, v, _ in by["provided.facilities"]}
    for s, rs in datasets:
        col = "설비ID" if "설비ID" in s["columns"] else "facility_id" if "facility_id" in s["columns"] else None
        if col:
            allowed = master | ({"SB-PV01+SB-PV02"} if s["table"] == "metadata.capacity_history" else set())
            if any(v[col] not in allowed for _, v, _ in rs):
                raise ValueError("미등록 설비ID: " + s["table"])
    checks.append("facility_ids_registered")
    g = {(v["설비ID"], v["일자"]): v for _, v, _ in by["provided.generation_daily"]}
    e = {(v["facility_id"], v["date"]): v for _, v, _ in by["metadata.gen_evidence_daily"]}
    if not g.keys() <= e.keys():
        raise ValueError("근거에 제공 발전량 행 누락")
    for key, v in e.items():
        if key not in g:
            if v["provided_status"] != "행 없음" or v["provided_generation_kwh"] is not None:
                raise ValueError(f"누락 근거 불일치: {key}")
            continue
        r = g[key]
        want = "값 결측" if r["발전량_kWh"] is None else "0값" if r["발전량_kWh"] == 0 else "값 있음"
        if v["provided_status"] != want:
            raise ValueError(f"근거-제공 상태 불일치: {key} {v['provided_status']} ≠ {want}")
        for a, b in [
            ("provided_generation_kwh", "발전량_kWh"),
            ("provided_raw_generation", "발전량_원본_kWh"),
            ("provided_capacity_kw", "설비용량_kW"),
        ]:
            if v[a] != r[b]:
                raise ValueError(f"근거-제공 수치 불일치: {key} {a}")
    checks.append("evidence_matches_provided_01")
    missing = {tuple(x.split(" ", 1)) for x in info.get("missing_days", [])}
    if {k for k, v in e.items() if v["provided_status"] == "행 없음"} != missing:
        raise ValueError("build_info.missing_days ≠ 근거의 행 없음 날짜")
    checks.append("missing_days_match")
    for _, v, raw in alerts:
        aid, ds = v["알림ID"], raw["해당일자"]
        if v["시작"] > v["종료"] or v["일수"] < 1:
            raise ValueError(f"{aid}: 알림 기간 오류")
        if v["원인판정"] != "하지 않음":
            raise ValueError(f"{aid}: 원인판정 정책 위반")
        if not isinstance(ds, list) or len(ds) != v["일수"]:
            raise ValueError(f"{aid}: 해당일자 수 ≠ 일수")
        norm = [convert_json(d, "date") for d in ds]
        if norm != sorted(set(norm)):
            raise ValueError(f"{aid}: 해당일자가 정렬·중복 조건 위반")
        if norm[0] != v["시작"] or norm[-1] != v["종료"]:
            raise ValueError(f"{aid}: 해당일자 처음·끝 ≠ 시작·종료")
        lost = [d for d in norm if (v["설비ID"], d) not in e]
        if lost:
            raise ValueError(f"{aid}: 해당일자 근거 없음 {lost[:3]}")
    checks.append("alert_affected_dates_valid")
    return ebid, checks


def load_inputs(provided, evidence):
    specs = json.loads((HERE / "mapping.json").read_text(encoding="utf-8"))
    outside = sorted({s["table"] for s in specs if s["table"].split(".", 1)[0] not in DATA_SCHEMAS})
    if outside:
        raise ValueError(f"데이터 영역 스키마({', '.join(DATA_SCHEMAS)}) 밖의 표: {outside}")
    datasets, manifest = [], []
    for spec in specs:
        f = (provided if spec["area"] == "provided" else evidence) / spec["file"]
        blob = f.read_bytes()
        records, stats = (read_csv_spec if spec["format"] == "csv" else read_json_spec)(spec, f, blob)
        manifest.append(
            dict(area=spec["area"], file=f.name, sha256=digest(blob), rows=len(records), quality=dict(stats))
        )
        datasets.append((spec, records))
    info_blob = (evidence / "build_info.json").read_bytes()
    info = json.loads(info_blob)
    manifest.append(dict(area="evidence", file="build_info.json", sha256=digest(info_blob)))
    ebid, checks = validate(datasets, info, manifest)
    # 03의 01~24시는 정산시간 위치(1..24) 그대로 보존. 시간대 이동 없음.
    smp_spec, smp = next((s, r) for s, r in datasets if s["table"] == "provided.smp_daily")
    hourly = dict(
        table="provided.smp_hourly",
        area="provided",
        file=smp_spec["file"],
        keys=["SMP지역", "일자", "정산시간"],
        columns={"SMP지역": "text", "일자": "date", "정산시간": "integer", "SMP": "numeric"},
    )
    hrs = []
    for _, v, raw in smp:
        for h in range(1, 25):
            row = {"SMP지역": raw["SMP지역"], "일자": raw["일자"], "정산시간": str(h), "SMP": raw[f"{h:02}시"]}
            vals = {c: convert(row[c], t) for c, t in hourly["columns"].items()}
            hrs.append((digest(canonical([row[k] for k in hourly["keys"]])), vals, row))
    datasets.append((hourly, hrs))
    # 알림 ↔ 해당일자 연결표. 상세 근거는 시작~종료가 아니라 이 날짜로만 조인한다.
    alert_spec, alerts = next((s, r) for s, r in datasets if s["table"] == "monitoring.alerts")
    adates = dict(
        table="monitoring.alert_dates",
        area="evidence",
        file=alert_spec["file"],
        keys=["알림ID", "일자"],
        columns={"알림ID": "text", "순번": "integer", "일자": "date", "설비ID": "text"},
    )
    ads = []
    for _, v, raw in alerts:
        for i, d in enumerate(raw["해당일자"], 1):
            row = {"알림ID": v["알림ID"], "순번": str(i), "일자": d, "설비ID": v["설비ID"]}
            vals = {c: convert(row[c], t) for c, t in adates["columns"].items()}
            ads.append((digest(canonical([row[k] for k in adates["keys"]])), vals, row))
    datasets.append((adates, ads))
    checks.append("alert_dates_derived")
    mapping_hash = digest((HERE / "mapping.json").read_bytes())
    code_hash = digest(Path(__file__).read_bytes())
    lid = digest(canonical({"version": VERSION, "mapping": mapping_hash, "code": code_hash, "inputs": manifest}))
    report = {
        "load_id": lid,
        "evidence_build_id": ebid,
        "evidence_generated_at": info.get("generated_at"),
        "etl_version": VERSION,
        "manifest": manifest,
        "rows": {s["table"]: len(r) for s, r in datasets},
        "checks_passed": checks,
        "upstream_quality": "UNREVIEWED",
        "db_execution": "NOT_RUN",
    }
    return datasets, info, report


def _col_type(t):
    return t[1] if isinstance(t, list) else t


def raw_type(spec):
    """JSON 원본(알림·근거)은 키 순서까지 보존하는 json, CSV 원본은 jsonb."""
    return "jsonb" if spec.get("format", "csv") == "csv" else "json"


def ordered(x):
    """키 순서를 바꾸지 않는 직렬화(json 열 저장용). 행 해시는 순서와 무관한 canonical로 계산한다."""
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def schema(datasets, schema_mode="create"):
    if schema_mode not in SCHEMA_MODES:
        raise ValueError(f"schema_mode는 {SCHEMA_MODES} 중 하나: {schema_mode}")
    parts = [f"CREATE SCHEMA IF NOT EXISTS {s};" for s in DATA_SCHEMAS] if schema_mode == "create" else []
    parts += [
        "CREATE TABLE IF NOT EXISTS pipeline.loads (load_id text PRIMARY KEY, etl_version text NOT NULL, evidence_build_id text NOT NULL, manifest jsonb NOT NULL, source_build_info json NOT NULL, upstream_quality text NOT NULL CHECK (upstream_quality IN ('UNREVIEWED','REVIEWED')), status text NOT NULL CHECK (status IN ('LOADING','VALIDATED')), created_at timestamptz NOT NULL DEFAULT now());",
        "CREATE TABLE IF NOT EXISTS pipeline.active_load (slot text PRIMARY KEY CHECK (slot='service'), load_id text NOT NULL REFERENCES pipeline.loads);",
    ]
    for s, _ in datasets:
        columns = ", ".join(ident(c) + " " + _col_type(t) for c, t in s["columns"].items())
        parts.append(
            f"CREATE TABLE IF NOT EXISTS {table(s['table'])} (load_id text NOT NULL REFERENCES pipeline.loads, row_key text NOT NULL, {columns}, source_file text NOT NULL, raw_record {raw_type(s)} NOT NULL, row_hash text NOT NULL, PRIMARY KEY(load_id,row_key));"
        )
        cols = [x for x in ["알림ID", "설비ID", "facility_id", "일자", "date", "시작"] if x in s["columns"]]
        if cols:
            parts.append(
                f"CREATE INDEX IF NOT EXISTS {ident(s['table'].replace('.', '_') + '_lookup')} ON {table(s['table'])} (load_id, "
                + ", ".join(ident(c) for c in cols)
                + ");"
            )
    return "\n".join(parts) + "\n"


def precreated_check():
    """사전 생성 모드 확인(DO 블록). 스키마 누락·소유자 불일치·다른 소유자의 객체·TEMP 없음이면 RAISE.
    스키마를 만들거나 소유권을 바꾸지 않는다. 적재 계정(current_user)이 스키마와 그 안 객체의 소유자여야 한다."""
    arr = "ARRAY[" + ",".join(literal(s) for s in DATA_SCHEMAS) + "]::text[]"
    return f"""DO $precreated$
DECLARE me oid := (SELECT oid FROM pg_roles WHERE rolname = current_user); missing text; wrong text; objs text;
BEGIN
 SELECT string_agg(s, ', ' ORDER BY s) INTO missing FROM unnest({arr}) AS s
  WHERE NOT EXISTS (SELECT 1 FROM pg_namespace n WHERE n.nspname = s);
 IF missing IS NOT NULL THEN
  RAISE EXCEPTION '사전 생성 모드: 데이터 스키마가 없습니다: %. 관리자가 data/db/admin/prepare_data_schemas.sql로 적재 계정 소유 스키마를 먼저 만들어야 합니다. 이 SQL은 스키마를 만들지 않습니다', missing;
 END IF;
 SELECT string_agg(n.nspname || '(소유자 ' || pg_get_userbyid(n.nspowner) || ')', ', ' ORDER BY n.nspname) INTO wrong
  FROM pg_namespace n WHERE n.nspname = ANY({arr}) AND n.nspowner <> me;
 IF wrong IS NOT NULL THEN
  RAISE EXCEPTION '사전 생성 모드: 스키마 소유자가 적재 계정(%)이 아닙니다: %. 소유권을 바꾸지 않습니다. 관리자가 확인해야 합니다', current_user, wrong;
 END IF;
 SELECT string_agg(n.nspname || '.' || c.relname || '(소유자 ' || pg_get_userbyid(c.relowner) || ')', ', ' ORDER BY n.nspname, c.relname) INTO objs
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = ANY({arr}) AND c.relowner <> me;
 IF objs IS NOT NULL THEN
  RAISE EXCEPTION '사전 생성 모드: 데이터 스키마 안에 적재 계정(%) 소유가 아닌 객체가 있습니다: %. 소유권을 바꾸지 않습니다', current_user, objs;
 END IF;
 IF NOT has_database_privilege(current_database(), 'TEMP') THEN
  RAISE EXCEPTION '사전 생성 모드: 적재 계정(%)에 DB TEMP 권한이 없습니다. 행 해시 검증과 활성화의 임시 표에 필요합니다', current_user;
 END IF;
END $precreated$;
"""


def write_precheck(path):
    """DB 접속 사전 점검 SQL(읽기 전용). 적재 계정으로 load.sql 전에 실행한다. 바꾸는 것이 없다."""
    with path.open("w", encoding="utf-8") as f:
        f.write(
            '\\set ON_ERROR_STOP on\n-- 사전 생성 모드 적재 전 점검. 적재 계정으로 실행: psql "$DATABASE_URL" -X -f precheck.sql\n'
            "-- 읽기 전용 트랜잭션에서 확인만 하고 되돌린다. 어긋나면 종료코드 3.\n"
            "BEGIN TRANSACTION READ ONLY;\n"
        )
        f.write(
            "SELECT current_user AS loader, r.rolsuper AS superuser, r.rolcreatedb AS createdb, r.rolcreaterole AS createrole,\n"
            "       has_database_privilege(current_database(), 'CONNECT') AS db_connect,\n"
            "       has_database_privilege(current_database(), 'TEMP') AS db_temp,\n"
            "       has_database_privilege(current_database(), 'CREATE') AS db_create\n"
            "  FROM pg_roles r WHERE r.rolname = current_user;\n"
        )
        f.write(precreated_check())
        f.write("ROLLBACK;\n\\echo precheck OK: 사전 생성 스키마·소유권·TEMP 확인\n")


def write_sql(path, datasets, info, report, schema_mode="create"):
    lid = report["load_id"]
    with path.open("w", encoding="utf-8") as f:
        f.write(
            "\\set ON_ERROR_STOP on\nBEGIN;\nSET LOCAL standard_conforming_strings = on;\nSELECT pg_advisory_xact_lock(87001401);\n"
        )
        if schema_mode == "precreated":
            f.write(precreated_check())
        f.write(schema(datasets, schema_mode))
        f.write(
            "INSERT INTO pipeline.loads(load_id,etl_version,evidence_build_id,manifest,source_build_info,upstream_quality,status) VALUES ("
            + ",".join(
                literal(x)
                for x in [
                    lid,
                    VERSION,
                    report["evidence_build_id"],
                    canonical(report["manifest"]),
                    ordered(info),
                    "UNREVIEWED",
                    "LOADING",
                ]
            )
            + ") ON CONFLICT (load_id) DO NOTHING;\n"
        )
        for s, rows in datasets:
            cols = ["load_id", "row_key", *s["columns"], "source_file", "raw_record", "row_hash"]
            dump = ordered if raw_type(s) == "json" else canonical
            expected = []
            for key, v, raw in rows:
                rh = digest(canonical(raw))
                expected.append((key, rh))
                vals = [lid, key, *v.values(), s["file"], dump(raw), rh]
                f.write(
                    f"INSERT INTO {table(s['table'])} ("
                    + ",".join(ident(c) for c in cols)
                    + ") VALUES ("
                    + ",".join(literal(x) for x in vals)
                    + ") ON CONFLICT (load_id,row_key) DO NOTHING;\n"
                )
            # 건수만이 아니라 원본 레코드 해시까지 확인(재적재 포함).
            f.write("CREATE TEMP TABLE expected_rows(row_key text PRIMARY KEY,row_hash text) ON COMMIT DROP;\n")
            if expected:
                f.write(
                    "INSERT INTO expected_rows VALUES "
                    + ",".join("(" + literal(k) + "," + literal(h) + ")" for k, h in expected)
                    + ";\n"
                )
            f.write(
                f"DO $check$ BEGIN IF (SELECT count(*) FROM {table(s['table'])} WHERE load_id={literal(lid)}) <> {len(rows)} OR EXISTS (SELECT 1 FROM expected_rows e LEFT JOIN {table(s['table'])} t ON t.load_id={literal(lid)} AND t.row_key=e.row_key WHERE t.row_hash IS DISTINCT FROM e.row_hash) THEN RAISE EXCEPTION 'Load verification failed: {s['table']}'; END IF; END $check$;\nDROP TABLE expected_rows;\n"
            )
        f.write(f"UPDATE pipeline.loads SET status='VALIDATED' WHERE load_id={literal(lid)};\nCOMMIT;\n")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--provided", type=Path, required=True)
    p.add_argument("--evidence", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--emit-sql", action="store_true")
    p.add_argument(
        "--schema-mode",
        choices=SCHEMA_MODES,
        default="create",
        help="create(기본): 로컬 초기화, load.sql이 스키마를 만든다. precreated: 관리자가 만든 적재 계정 소유 스키마만 쓴다",
    )
    a = p.parse_args()
    ds, info, report = load_inputs(a.provided, a.evidence)
    report["schema_mode"] = a.schema_mode
    a.output.mkdir(parents=True, exist_ok=True)
    (a.output / "validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (a.output / "schema.sql").write_text(schema(ds, a.schema_mode), encoding="utf-8")
    if a.emit_sql:
        write_sql(a.output / "load.sql", ds, info, report, a.schema_mode)
        if a.schema_mode == "precreated":
            write_precheck(a.output / "precheck.sql")
    print(
        json.dumps(
            {k: report[k] for k in ("load_id", "evidence_build_id", "rows", "checks_passed", "db_execution")},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
