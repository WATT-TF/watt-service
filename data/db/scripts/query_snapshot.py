"""조회 결과 스냅숏: 알림 목록·상세·전후 기간·설비 대조 결과를 JSON 텍스트로 저장한다.

같은 사례를 파일 기반(watt_data.evidence)과 DB 기반(repository.py)으로 떠서 바이트 단위로 비교하는 데 쓴다.
사례 범위는 data/db/test_db_contract.py와 같다(목록 필터 10종, 알림마다 상세·기간 7일·설비 대조, 두 알림의 기간 1·3·31일, 오류 5종).

  파일: query_snapshot.py --mode file --results data/evidence/results --out a.json        (00·01은 WATT_POC_INPUT)
  DB:   query_snapshot.py --mode db --repo-dir DB --active --out b.json              (DATABASE_URL 필요)
        query_snapshot.py --mode db --repo-dir DB --load-id <id> --unreviewed --out c.json

--active는 서비스 경로(get_active_load + require_reviewed=True)로 조회한다. --unreviewed는 검토 전 적재 확인용이다.
DATABASE_URL 값은 출력하지 않는다.
"""

import argparse
import hashlib
import importlib
import json
import os
import sys
from pathlib import Path

FILTERS = [
    None,
    {"facility_id": "SB-PV01"},
    {"facility_id": ["BR-PV03", "SB-PV02"], "level": "확인 요청"},
    {"type": "MISSING_ROW"},
    {"type": ["ZERO_GEN", "CAPACITY_CHANGE"]},
    {"level": "정보"},
    {"start": "2024-12-15", "end": "2024-12-15"},
    {"start": "2026-01-01"},
    {"end": "2023-12-31"},
    {"facility_id": "NO-SUCH"},
]
EXTRA_DAYS = [("MISSING_ROW-SB-PV01-2024-12-12", d) for d in (1, 3, 31)] + [
    ("UNIT_CORRECTED-BR-PV03-2025-01-01", d) for d in (1, 3, 31)
]


def build(api, alert_ids):
    """api: list(f), detail(a), period(a, d), facility(a). 결과는 (사례 이름, JSON 텍스트 또는 오류 이름)."""
    out = []

    def keep(name, call):
        try:
            out.append([name, json.dumps(call(), ensure_ascii=False)])
        except Exception as e:  # noqa: BLE001 - 오류 종류도 비교 대상
            out.append([name, "ERROR " + type(e).__name__])

    for f in FILTERS:
        keep("list " + json.dumps(f, ensure_ascii=False), lambda f=f: api["list"](f))
    for a in alert_ids:
        keep("detail " + a, lambda a=a: api["detail"](a))
        keep("period7 " + a, lambda a=a: api["period"](a, 7))
        keep("facility " + a, lambda a=a: api["facility"](a))
    for a, d in EXTRA_DAYS:
        keep(f"period{d} {a}", lambda a=a, d=d: api["period"](a, d))
    keep("error detail NO-SUCH", lambda: api["detail"]("NO-SUCH"))
    keep("error period NO-SUCH", lambda: api["period"]("NO-SUCH", 7))
    keep("error facility NO-SUCH", lambda: api["facility"]("NO-SUCH"))
    keep("error period days=0", lambda: api["period"](alert_ids[0], 0))
    keep("error list bad key", lambda: api["list"]({"facilty": "x"}))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mode", choices=["file", "db"], required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--results", type=Path, help="근거 폴더(alerts.json 등). 알림 ID 목록도 여기서 읽는다")
    p.add_argument("--repo-dir", type=Path, help="DB 모드: repository.py가 있는 폴더(이전·새 코드 선택)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--active", action="store_true", help="DB 모드: 서비스 포인터 적재를 검토 완료 조건으로 조회")
    g.add_argument("--load-id", help="DB 모드: 지정 적재 조회")
    p.add_argument("--unreviewed", action="store_true", help="DB 모드 --load-id: 검토 전 적재 허용")
    a = p.parse_args()
    if a.out.exists():
        sys.exit(f"중단: 출력 파일이 이미 있음 {a.out}")
    root = Path(__file__).resolve().parents[2]
    results = (a.results or root / "data" / "evidence" / "results").resolve()
    alert_ids = [x["알림ID"] for x in json.loads((results / "alerts.json").read_text(encoding="utf-8"))]
    meta = {"mode": a.mode, "alerts": len(alert_ids)}
    if a.mode == "file":
        sys.path.insert(0, str(root))
        fq = importlib.import_module("watt_data.evidence.alert_query")
        fc = importlib.import_module("watt_data.evidence.alert_compare")
        api = {
            "list": lambda f: fq.get_alert_list(f, results),
            "detail": lambda x: fq.get_alert_detail(x, results),
            "period": lambda x, d: fc.get_alert_period_comparison(x, d, results),
            "facility": lambda x: fc.get_alert_facility_comparison(x, results),
        }
        rows = build(api, alert_ids)
    else:
        if not a.repo_dir or not (a.active or a.load_id):
            sys.exit("DB 모드에는 --repo-dir와 --active 또는 --load-id가 필요함")
        import psycopg

        sys.path.insert(0, str(a.repo_dir.resolve()))
        db = importlib.import_module("repository")
        meta["repository"] = str(Path(db.__file__).resolve())
        with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
            if a.active:
                lid, reviewed = db.get_active_load(conn), True
            else:
                lid, reviewed = a.load_id, not a.unreviewed
            meta.update(load_id=lid, require_reviewed=reviewed)
            api = {
                "list": lambda f: db.get_alert_list(conn, lid, f, reviewed),
                "detail": lambda x: db.get_alert_detail(conn, lid, x, reviewed),
                "period": lambda x, d: db.get_alert_period_comparison(conn, lid, x, d, reviewed),
                "facility": lambda x: db.get_alert_facility_comparison(conn, lid, x, reviewed),
            }
            rows = build(api, alert_ids)
    text = json.dumps(rows, ensure_ascii=False, indent=0) + "\n"
    with a.out.open("x", encoding="utf-8") as f:
        f.write(text)
    errors = sum(r[1].startswith("ERROR ") for r in rows)
    meta.update(cases=len(rows), error_cases=errors, sha256=hashlib.sha256(text.encode()).hexdigest())
    print(json.dumps(meta, ensure_ascii=False))


if __name__ == "__main__":
    main()
