"""SMP 현황 × 리플레이 PG16 시험 — be 계정(watt_app)으로 리플레이 뷰를 읽는다.

scripts/replay_pg16_check.sh 가 test_replay_home_db.py 다음에 부른다(같은 임시 DB, reset으로 새 세대를 만들어 쓴다).
환경변수(없으면 건너뜀): REPLAY_TEST_REPLAY_URL, REPLAY_TEST_APP_URL, REPLAY_TEST_READONLY_URL, REPLAY_TEST_ADMIN_URL,
WATT_DATA_DIR(제공 00~04).

확인: 기간 생략 = 최근 완료월(끝난 달이 없으면 이번 달 1일 ~ 공개 상한), 끝만 주면 그 달 1일부터, 일별·요약·전년 비교·정산시간별 평균 = 제공 03 CSV에서 다시 계산한 값,
추정 정산액 = 채점 도구 get_settlement(전체·설비 지정), 공개 상한 뒤·자료 시작 전 거부, 윤년 전년 2/29 포함, 공개 안 된 설비 거부, 전년 일부만 있으면 비교 안 함.
기대값을 적어 두지 않고 매번 CSV에서 다시 계산한다.
"""

import csv
import os
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

try:
    import psycopg
except ImportError:  # pragma: no cover
    psycopg = None

URLS = {k: os.environ.get(f"REPLAY_TEST_{k.upper()}_URL") for k in ("replay", "app", "readonly", "admin")}
READY = bool(psycopg and all(URLS.values()) and os.environ.get("WATT_DATA_DIR"))
D = date.fromisoformat


def _smp_rows(folder):
    path = next(Path(folder).glob("03_*.csv"))
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {D(row["일자"]): row for row in csv.DictReader(handle)}


def _series(rows, column, start, end):
    return [(d, Decimal(r[column])) for d, r in sorted(rows.items()) if start <= d <= end and r[column].strip()]


@unittest.skipUnless(READY, "REPLAY_TEST_*_URL·WATT_DATA_DIR·psycopg 필요(scripts/replay_pg16_check.sh)")
class ReplaySmpDbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from watt_data.db import repository
        from watt_data.query import registry
        from watt_data.query.frames import load_frames
        from watt_data.replay import cli

        cls.cli, cls.repo, cls.registry = cli, repository, registry
        cls.folder = os.environ["WATT_DATA_DIR"]
        cls.smp = _smp_rows(cls.folder)
        cls.frames = load_frames(Path(cls.folder))
        cls.app = psycopg.connect(URLS["app"], autocommit=True)
        os.environ["WATT_REPLAY_DATABASE_URL"] = URLS["replay"]

    @classmethod
    def tearDownClass(cls):
        cls.app.close()

    def move(self, *argv):
        self.assertEqual(self.cli.main(list(argv)), 0, argv)

    def overview(self, **kw):
        return self.repo.get_smp_overview(self.app, **kw)

    def settlement(self, start, end, facilities=None):
        args = {"start_date": start.isoformat(), "end_date": end.isoformat()}
        if facilities:
            args["facility_ids"] = facilities
        return self.registry.call("get_settlement", args, self.frames).values[0].value

    def check_series(self, got, column, start, end):
        cur = _series(self.smp, column, start, end)
        self.assertEqual(got["daily"], [{"date": d.isoformat(), "value": float(v)} for d, v in cur])
        mean = sum(v for _, v in cur) / len(cur)
        self.assertAlmostEqual(got["summary"]["mean"], float(mean), places=9)
        high = max(v for _, v in cur)
        self.assertEqual(got["summary"]["high"]["value"], float(high))
        self.assertEqual(got["summary"]["high"]["date"], next(d for d, v in cur if v == high).isoformat())
        self.assertEqual(got["summary"]["missing_days"], (end - start).days + 1 - len(cur))
        return mean

    def check_hourly(self, got, start, end):
        days = [r for d, r in self.smp.items() if start <= d <= end]
        for item in got["hourly"]:
            values = [Decimal(r[f"{item['hour']:02}시"]) for r in days if r[f"{item['hour']:02}시"].strip()]
            self.assertEqual(item["days"], len(values))
            self.assertAlmostEqual(item["mean"], float(sum(values) / len(values)), places=9)
        self.assertEqual([h["hour"] for h in got["hourly"]], list(range(1, 25)))

    def test_01_default_period_and_values(self):
        self.move("reset", "--start", "2025-09-01")  # 공개 상한 2025-08-31
        got = self.overview()
        start, end = D("2025-08-01"), D("2025-08-31")  # 생략 = 최근 완료월(공개 상한이 말일이라 그달)
        self.assertEqual((got["request"]["start"], got["request"]["end"]), (start.isoformat(), end.isoformat()))
        self.assertEqual(got["status"], "ok")
        mean = self.check_series(got, "SMP_주간평균_07to18", start, end)
        prev = _series(self.smp, "SMP_주간평균_07to18", D("2024-08-01"), D("2024-08-31"))
        prev_mean = sum(v for _, v in prev) / len(prev)
        self.assertEqual(got["yoy"]["status"], "ok")
        self.assertAlmostEqual(got["yoy"]["mean"], float(prev_mean), places=9)
        self.assertAlmostEqual(got["yoy"]["change_pct"], float((mean - prev_mean) / prev_mean * 100), places=9)
        self.check_hourly(got, start, end)
        self.assertAlmostEqual(got["settlement"]["total_won"], self.settlement(start, end), places=2)
        self.assertEqual(got["settlement"]["facility_ids"], None)

    def test_02_kind_facility_and_rejections(self):
        start, end = D("2025-06-10"), D("2025-07-20")
        got = self.overview(smp_kind="max", start=start, end=end, facility_ids=["BR-PV03"])
        self.check_series(got, "SMP_최대", start, end)
        self.assertEqual([m["month"] for m in got["monthly"]], ["2025-06", "2025-07"])
        self.assertAlmostEqual(got["settlement"]["total_won"], self.settlement(start, end, ["BR-PV03"]), places=2)
        with self.assertRaises(self.repo.SmpOverviewRequestError) as err:
            self.overview(end="2025-09-01")  # 공개 상한 뒤
        self.assertEqual(err.exception.code, "out_of_range")
        with self.assertRaises(self.repo.SmpOverviewRequestError) as err:
            self.overview(facility_ids=["BR-PV99"])
        self.assertEqual(err.exception.code, "unknown_facility")

    def test_03_previous_year_partial_and_2026(self):
        self.move("reset", "--start", "2026-09-01")  # 끝까지 공개
        early = self.overview(start="2024-10-15", end="2024-11-15")  # 전년 기간이 03 시작(2023-11-01) 전에 걸친다
        self.assertEqual((early["yoy"]["status"], early["yoy"]["reason"]), ("no_data", "prev_incomplete"))
        start, end = D("2026-03-15"), D("2026-04-15")  # 2026-04-01 설비 구성 변경을 지나는 기간
        got = self.overview(start=start, end=end)
        self.check_series(got, "SMP_주간평균_07to18", start, end)
        self.assertAlmostEqual(got["settlement"]["total_won"], self.settlement(start, end), places=2)
        self.assertEqual(got["source"]["public_until"], "2026-08-31")
        last = self.overview()
        self.assertEqual(last["request"]["end"], "2026-08-31")
        self.assertEqual(last["request"]["start"], (D("2026-07-31") + timedelta(1)).isoformat())

    def test_04_default_period_mid_month_and_no_whole_month(self):
        self.move("reset", "--start", "2025-03-21")  # 공개 상한 03-20(그달 말일이 아님)
        got = self.overview()
        self.assertEqual((got["request"]["start"], got["request"]["end"]), ("2025-02-01", "2025-02-28"))  # 전달
        self.check_series(got, "SMP_주간평균_07to18", D("2025-02-01"), D("2025-02-28"))
        leap = _series(self.smp, "SMP_주간평균_07to18", D("2024-02-01"), D("2024-02-29"))  # 전년 2월은 29일까지
        self.assertEqual(
            (got["yoy"]["status"], got["yoy"]["end"], got["yoy"]["observed_days"]), ("ok", "2024-02-29", 29)
        )
        self.assertAlmostEqual(got["yoy"]["mean"], float(sum(v for _, v in leap) / len(leap)), places=9)
        self.assertEqual(got["prev_daily"][-1]["date"], "2024-02-29")
        for kw in (
            {"start": "2023-10-31", "end": "2023-11-30"},
            {"start": "2025-04-01"},
        ):  # 자료 시작 전 · 공개 상한 뒤
            with self.assertRaises(self.repo.SmpOverviewRequestError) as err:
                self.overview(**kw)
            self.assertEqual(err.exception.code, "out_of_range", kw)
        only_end = self.overview(end="2025-03-20")
        self.assertEqual(only_end["request"]["start"], "2025-03-01")  # 끝만 주면 그 달 1일부터
        cut = self.overview(start="2025-02-21", end="2025-03-20")
        self.assertEqual([m["change_pct"] for m in cut["monthly"]], [None, None])  # 며칠짜리 달끼리 비교하지 않음
        self.move("reset", "--start", "2023-11-16")  # 공개 상한 2023-11-15: 자료 시작(2023-11-01) 뒤 끝난 달이 없다
        early = self.overview()
        self.assertEqual((early["request"]["start"], early["request"]["end"]), ("2023-11-01", "2023-11-15"))
        self.assertEqual(early["status"], "ok")


if __name__ == "__main__":
    unittest.main()
