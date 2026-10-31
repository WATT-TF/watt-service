"""파일 기반 조회 결과 ↔ DB 기반 조회 결과 동등성 검증(PostgreSQL 필요).

환경변수: DATABASE_URL, LOAD_ID (필수, 없으면 건너뜀), WATT_POC_INPUT(제공 00·01 폴더), EVIDENCE_RESULTS(기본 ../evidence/results)
명시적 입력 오류는 연결 의존 검사를 건너뛰기 전에 실패한다.
실행: DATABASE_URL=... LOAD_ID=... data/db/.venv/bin/python -m unittest data/db/test_db_contract.py -v
비교: 값·자료형(int/float/str/bool/null 구분)·목록 순서·해당일자·출처·한계, 그리고 JSON 직렬화 텍스트 전체.
동등성은 검토 상태와 상관없이 require_reviewed=False로 호출한다. 검토 요구 동작은 test_load_gate가 LOAD_ID의
검토 상태(UNREVIEWED면 서비스 조회 거부, REVIEWED면 서비스 조회도 같은 결과)에 따라 확인한다.
"""

import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

URL, LOAD_ID = os.environ.get("DATABASE_URL"), os.environ.get("LOAD_ID")
from input_paths import EVIDENCE_FILES, PROVIDED_DEFAULT, PROVIDED_FILES, input_directory

# Validate explicit paths even when the connection-dependent tests will skip.
input_directory("WATT_POC_INPUT", PROVIDED_DEFAULT, PROVIDED_FILES[:2])
RESULTS, _ = input_directory("EVIDENCE_RESULTS", HERE.parent / "evidence" / "results", EVIDENCE_FILES[:4])
try:
    import psycopg
except ImportError:  # pragma: no cover
    psycopg = None

import repository as db  # noqa: E402

from watt_data.evidence import alert_compare as fc  # noqa: E402
from watt_data.evidence import alert_query as fq

READY = bool(URL and LOAD_ID and psycopg)


def diff(a, b, path="$"):
    """자료형까지 엄격하게 비교(1 과 1.0, 0 과 None, True 와 1을 구분)."""
    if type(a) is not type(b):
        return [f"{path}: 자료형 {type(a).__name__} ≠ {type(b).__name__} ({a!r} / {b!r})"]
    if isinstance(a, dict):
        if list(a) != list(b):
            return [f"{path}: 키(순서 포함) {list(a)} ≠ {list(b)}"]
        return [d for k in a for d in diff(a[k], b[k], f"{path}.{k}")]
    if isinstance(a, list):
        if len(a) != len(b):
            return [f"{path}: 길이 {len(a)} ≠ {len(b)}"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in diff(x, y, f"{path}[{i}]")]
    return [] if a == b else [f"{path}: {a!r} ≠ {b!r}"]


class Comparator(unittest.TestCase):
    """비교 함수가 실제 차이를 잡는지(DB 없이 실행)."""

    def test_detects_differences(self):
        self.assertTrue(diff(1, 1.0))  # int / float
        self.assertTrue(diff(None, 0))  # null / 0
        self.assertTrue(diff(True, 1))  # bool / int
        self.assertTrue(diff({"a": 1, "b": 2}, {"b": 2, "a": 1}))  # 키 순서
        self.assertTrue(diff([1, 2], [2, 1]))  # 목록 순서
        self.assertTrue(diff({"x": [{"v": 0.1}]}, {"x": [{"v": 0.2}]}))
        self.assertEqual(diff({"a": [1, None, "x"]}, {"a": [1, None, "x"]}), [])


@unittest.skipUnless(READY, "DATABASE_URL·LOAD_ID·psycopg 필요")
class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = psycopg.connect(URL, autocommit=True)
        cls.alerts = json.loads((RESULTS / "alerts.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def same(self, file_res, db_res, label):
        d = diff(file_res, db_res)
        self.assertEqual(d, [], f"{label}: {d[:5]}")
        self.assertEqual(json.dumps(file_res, ensure_ascii=False), json.dumps(db_res, ensure_ascii=False), label)

    def test_list_filters(self):
        cases = [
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
        for f in cases:
            with self.subTest(filters=f):
                self.same(fq.get_alert_list(f, RESULTS), db.get_alert_list(self.conn, LOAD_ID, f, False), f"list {f}")

    def test_detail_all_alerts(self):
        for a in self.alerts:
            with self.subTest(alert=a["알림ID"]):
                f = fq.get_alert_detail(a["알림ID"], RESULTS)
                d = db.get_alert_detail(self.conn, LOAD_ID, a["알림ID"], False)
                self.same(f, d, a["알림ID"])
                self.assertEqual(d["affected_dates"], a["해당일자"])
                self.assertEqual([x["date"] for x in d["daily_evidence"]], a["해당일자"])

    def test_period_all_alerts(self):
        for a in self.alerts:
            with self.subTest(alert=a["알림ID"]):
                self.same(
                    fc.get_alert_period_comparison(a["알림ID"], 7, RESULTS),
                    db.get_alert_period_comparison(self.conn, LOAD_ID, a["알림ID"], 7, False),
                    a["알림ID"],
                )
        for aid in ("MISSING_ROW-SB-PV01-2024-12-12", "UNIT_CORRECTED-BR-PV03-2025-01-01"):
            for days in (1, 3, 31):
                self.same(
                    fc.get_alert_period_comparison(aid, days, RESULTS),
                    db.get_alert_period_comparison(self.conn, LOAD_ID, aid, days, False),
                    f"{aid} days={days}",
                )

    def test_facility_all_alerts(self):
        for a in self.alerts:
            with self.subTest(alert=a["알림ID"]):
                self.same(
                    fc.get_alert_facility_comparison(a["알림ID"], RESULTS),
                    db.get_alert_facility_comparison(self.conn, LOAD_ID, a["알림ID"], False),
                    a["알림ID"],
                )

    def test_null_and_zero_kept_apart(self):
        d = db.get_alert_detail(self.conn, LOAD_ID, "MISSING_ROW-SB-PV01-2024-12-12", False)
        for x in d["daily_evidence"]:
            self.assertIsNone(x["provided"]["generation_kwh"])
            self.assertIs(type(x["solar_api"]["generation_kwh"]), int)
            self.assertEqual(x["solar_api"]["generation_kwh"], 0)
        p = db.get_alert_period_comparison(self.conn, LOAD_ID, "MISSING_ROW-SB-PV01-2024-12-12", 7, False)
        ev = [s for s in p["segments"] if s["name"] == "event"][0]
        self.assertIsNone(ev["sum_kwh"])
        u = db.get_alert_detail(self.conn, LOAD_ID, "UNIT_CORRECTED-BR-PV03-2025-01-01", False)
        self.assertEqual(len(u["daily_evidence"]), 180)  # 시작~종료 181일이 아니라 해당일자 180일

    def test_error_parity(self):
        checks = [
            (
                lambda: fq.get_alert_detail("NO-SUCH", RESULTS),
                lambda: db.get_alert_detail(self.conn, LOAD_ID, "NO-SUCH", False),
                fq.AlertNotFoundError,
            ),
            (
                lambda: fc.get_alert_period_comparison("NO-SUCH", 7, RESULTS),
                lambda: db.get_alert_period_comparison(self.conn, LOAD_ID, "NO-SUCH", 7, False),
                fq.AlertNotFoundError,
            ),
            (
                lambda: fc.get_alert_facility_comparison("NO-SUCH", RESULTS),
                lambda: db.get_alert_facility_comparison(self.conn, LOAD_ID, "NO-SUCH", False),
                fq.AlertNotFoundError,
            ),
            (
                lambda: fc.get_alert_period_comparison(self.alerts[0]["알림ID"], 0, RESULTS),
                lambda: db.get_alert_period_comparison(self.conn, LOAD_ID, self.alerts[0]["알림ID"], 0, False),
                ValueError,
            ),
            (
                lambda: fq.get_alert_list({"facilty": "x"}, RESULTS),
                lambda: db.get_alert_list(self.conn, LOAD_ID, {"facilty": "x"}, False),
                ValueError,
            ),
        ]
        for f_call, d_call, exc in checks:
            with self.assertRaises(exc):
                f_call()
            with self.assertRaises(exc):
                d_call()

    def test_load_gate(self):
        with self.conn.cursor() as cur:
            cur.execute("SELECT upstream_quality FROM pipeline.loads WHERE load_id=%s", (LOAD_ID,))
            row = cur.fetchone()
            cur.execute("SELECT count(*) FROM pipeline.active_load")
            active = cur.fetchone()[0]
        if row is not None and row[0] == "REVIEWED":  # 검토 뒤에는 서비스 조회(require_reviewed=True)도 같은 결과
            self.same(fq.get_alert_list(None, RESULTS), db.get_alert_list(self.conn, LOAD_ID), "list reviewed")
        else:
            with self.assertRaises(db.LoadNotAvailableError):  # 검토 전 적재는 서비스 조회 거부
                db.get_alert_list(self.conn, LOAD_ID)
        with self.assertRaises(db.LoadNotAvailableError):
            db.get_alert_list(self.conn, "no-such-load", None, False)
        if active == 0:
            with self.assertRaises(db.LoadNotAvailableError):
                db.get_active_load(self.conn)


if __name__ == "__main__":
    unittest.main()
