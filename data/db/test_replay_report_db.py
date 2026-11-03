"""운영보고서 × 리플레이 PG16 시험(P3-D05) — 진행 중 알림을 과거 보고서 종료일로 자르는지 본다.

scripts/replay_pg16_check.sh 가 test_replay_db.py 다음에 부른다(같은 임시 DB, 새 세대를 만들어 쓴다).
환경변수(없으면 건너뜀): REPLAY_TEST_REPLAY_URL, REPLAY_TEST_APP_URL, REPLAY_TEST_READONLY_URL, REPLAY_TEST_ADMIN_URL,
WATT_DATA_DIR(제공 00~04).

확인: be 계정(watt_app)으로 `repository.get_replay_report_alerts`를 읽으면 v_clock과 같은 세대·기준일이 나오고,
리플레이 쪽 알림은 공개 상한까지 늘어나 있어도 보고서에서는 종료일까지만 센 끝날·일수가 나온다.
알림 날짜(SB-PV01 2024-12-12~17 행 없음, 2025년 상반기 단위 보정)는 제공 README 알려진 한계에 적힌 구간이다.
"""

import os
import unittest
from datetime import date

try:
    import psycopg
except ImportError:  # pragma: no cover
    psycopg = None

URLS = {k: os.environ.get(f"REPLAY_TEST_{k.upper()}_URL") for k in ("replay", "app", "readonly", "admin")}
READY = bool(psycopg and all(URLS.values()))
D = date.fromisoformat
CHECKS = ("input_check", "row_check_04", "aggregate_check", "future_data_block")


@unittest.skipUnless(READY, "REPLAY_TEST_*_URL·psycopg 필요(scripts/replay_pg16_check.sh)")
class ReplayReportDbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from watt_data.db import repository
        from watt_data.replay import cli
        from watt_data.report import ReportRequestError, build_report_body

        cls.cli, cls.repo, cls.request_error = cli, repository, ReportRequestError
        cls.build = staticmethod(build_report_body)
        cls.app = psycopg.connect(URLS["app"], autocommit=True)
        os.environ["WATT_REPLAY_DATABASE_URL"] = URLS["replay"]

    @classmethod
    def tearDownClass(cls):
        cls.app.close()

    def move(self, *argv):
        self.assertEqual(self.cli.main(list(argv)), 0, argv)

    def q(self, sql, args=()):
        return self.app.execute(sql, args).fetchall()

    def replay_alert(self, alert_id):
        """리플레이 쪽(지금 공개 상한 기준) 끝날·일수·끝 확정 여부."""
        return self.q(
            "SELECT period_end, affected_days, end_confirmed FROM replay.v_alerts WHERE alert_id = %s", (alert_id,)
        )[0]

    def replay_days(self, alert_id, start, end):
        rows = self.q(
            'SELECT "일자" FROM replay.v_alert_days WHERE alert_id = %s AND "일자" BETWEEN %s AND %s ORDER BY 1',
            (alert_id, start, end),
        )
        return [r[0] for r in rows]

    def report(self, start, kind="weekly"):
        got = self.repo.get_replay_report_alerts(self.app)
        (clock,) = self.q("SELECT replay_generation, as_of_date, public_until FROM replay.v_clock")
        self.assertEqual((got.snapshot.replay_generation, got.as_of_date, got.public_until), clock)
        body = self.build(kind, start, mode="replay", as_of=got.as_of_date, alerts=got.snapshot)
        results = {c["check"]: c["result"] for c in body["verification"]}
        self.assertEqual({k: results[k] for k in CHECKS}, dict.fromkeys(CHECKS, "pass"))
        self.assertEqual(body["basis"]["alerts"]["replay_generation"], clock[0])
        self.assertEqual(body["basis"]["data_until"], clock[2].isoformat())
        return got, body

    def test_01_ongoing_missing_row_is_cut_at_report_end(self):
        self.move("reset", "--start", "2024-12-15")
        self.move("advance", "--to", "2024-12-17")  # 공개 상한 12-16
        alert_id = "MISSING_ROW-SB-PV01-2024-12-12"
        self.assertEqual(self.replay_alert(alert_id), (D("2024-12-16"), 5, False))  # 리플레이 쪽은 아직 진행 중
        _, body = self.report("2024-12-09")  # 12-09~12-15
        item = next(a for a in body["checks"]["alerts"]["items"] if a["alert_id"] == alert_id)
        self.assertEqual(
            (item["start"], item["end"], item["days_in_period"], item["days_total"]), ("2024-12-12", "2024-12-15", 4, 4)
        )
        missing = [x for x in body["checks"]["missing_rows"]["items"] if x["facility_id"] == "SB-PV01"]
        self.assertEqual([x["date"] for x in missing], ["2024-12-12", "2024-12-13", "2024-12-14", "2024-12-15"])
        with self.assertRaises(self.request_error) as err:  # 다음 주는 공개 상한 뒤라 끝나지 않음
            self.report("2024-12-16")
        self.assertEqual(err.exception.code, "period_incomplete")

    def test_02_ongoing_unit_correction_is_cut_at_report_end(self):
        self.move("advance", "--to", "2025-03-05")  # 공개 상한 03-04
        start, end = D("2025-02-24"), D("2025-03-02")
        _, body = self.report(start.isoformat())
        items = [a for a in body["checks"]["alerts"]["items"] if a["type"] == "UNIT_CORRECTED"]
        self.assertTrue(items)
        for item in items:
            with self.subTest(alert=item["alert_id"]):
                replay_end, *_ = self.replay_alert(item["alert_id"])
                self.assertGreater(replay_end, end)  # 리플레이 쪽은 보고서 종료일 뒤까지 늘어나 있다
                upto_end = self.replay_days(item["alert_id"], D("2023-11-01"), end)
                self.assertEqual(item["end"], upto_end[-1].isoformat())
                self.assertEqual(item["days_total"], len(upto_end))
                self.assertEqual(item["days_in_period"], len(self.replay_days(item["alert_id"], start, end)))
                self.assertEqual((item["level"], item["type_label"]), ("정보", "2025년 상반기 단위 불일치 구간 보정"))
        self.assertIn("UNIT_CORRECTED_2025H1", [c["code"] for c in body["limits"]["caveats"]])

    def test_03_monthly_report_cuts_ongoing_alerts(self):
        """월간(P3-D04) × 리플레이 알림(P3-D05): 2025-05-03까지 진행하면 단위 보정 알림은 리플레이 쪽에서 05-02까지 늘어나
        있지만, 2025-04 월간 보고서에서는 04-30까지만 센다. 효율 저하일 후보 수 = 리플레이 알림-날짜 중 4월 날짜 수."""
        self.move("advance", "--to", "2025-05-03")  # 공개 상한 05-02
        start, end = D("2025-04-01"), D("2025-04-30")
        _, body = self.report(start.isoformat(), kind="monthly")
        items = body["checks"]["alerts"]["items"]
        unit = [a for a in items if a["type"] == "UNIT_CORRECTED"]
        self.assertTrue(unit)
        for item in unit:
            with self.subTest(alert=item["alert_id"]):
                self.assertGreater(self.replay_alert(item["alert_id"])[0], end)
                upto_end = self.replay_days(item["alert_id"], D("2023-11-01"), end)
                self.assertEqual((item["end"], item["days_total"]), (upto_end[-1].isoformat(), len(upto_end)))
                self.assertEqual(item["days_in_period"], len(self.replay_days(item["alert_id"], start, end)))
        low_eff_days = self.q(
            "SELECT count(*) FROM replay.v_alert_days d JOIN replay.v_alerts a USING (generation, alert_id) "
            'WHERE a.type = %s AND d."일자" BETWEEN %s AND %s',
            ("LOW_EFFICIENCY", start, end),
        )[0][0]
        low_eff = body["checks"]["low_efficiency"]
        self.assertEqual((low_eff["status"], low_eff["facility_days"]), ("applied", low_eff_days))
        asks = sum(a["level"] == "확인 요청" for a in items)
        self.assertEqual(body["checks"]["alerts"]["by_level"]["확인 요청"], asks)
        with self.assertRaises(self.request_error) as err:  # 5월은 공개 상한 05-02라 끝나지 않음
            self.report("2025-05-01", kind="monthly")
        self.assertEqual(err.exception.code, "period_incomplete")


if __name__ == "__main__":
    unittest.main()
