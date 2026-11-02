"""홈 요약 × 비상 경로(provided.* 적재본) PG16 시험(P3-D06). scripts/pg16_check.sh 9단계가 부른다.

환경변수(없으면 건너뜀): DATABASE_URL, LOAD_ID, WATT_POC_INPUT(제공 00~04 폴더).
확인: 공개 상한 = 데이터 끝(README 4행)·생략 날짜 = 그날, SMP·기상 값 = 제공 CSV(첫날 전날 없음, 일사 관측 전·부분 관측일 사유),
2026년 기상 no_data, 공개 상한 뒤 거부, 응답 출처에 load_id.
"""

import os
import sys
import unittest
from datetime import date
from pathlib import Path

try:
    import psycopg
except ImportError:  # pragma: no cover
    psycopg = None

sys.path.insert(0, str(Path(__file__).resolve().parent))
from home_expect import check_smp, check_weather  # noqa: E402

URL, LOAD_ID, FOLDER = os.environ.get("DATABASE_URL"), os.environ.get("LOAD_ID"), os.environ.get("WATT_POC_INPUT")
READY = bool(psycopg and URL and LOAD_ID and FOLDER)
D = date.fromisoformat


@unittest.skipUnless(READY, "DATABASE_URL·LOAD_ID·WATT_POC_INPUT·psycopg 필요(scripts/pg16_check.sh)")
class HomeSummaryLoadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from watt_data.db import repository

        cls.repo = repository
        cls.conn = psycopg.connect(URL, autocommit=True)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def summary(self, day=None):
        return self.repo.get_dashboard_summary(self.conn, mode="normal", day=day, load_id=LOAD_ID)

    def test_default_date_is_data_end(self):
        got = self.summary()
        self.assertEqual(
            got["data_basis"],
            {"mode": "normal", "as_of_date": "2026-09-01", "public_until": "2026-08-31", "replay_generation": None},
        )
        self.assertEqual(got["requested_date"], "2026-08-31")
        self.assertEqual(got["smp"]["source"]["load_id"], LOAD_ID)
        check_smp(self, got["smp"], FOLDER, D("2026-08-31"))
        weather = got["weather"]
        self.assertEqual(
            (weather["status"], weather["reason"], weather["last_available"]),
            ("no_data", "NO_WEATHER_2026", "2025-12-31"),
        )

    def test_days_match_provided_csv(self):
        for day in ("2023-11-01", "2024-03-05", "2024-03-07", "2024-11-19", "2025-06-30", "2025-12-31"):
            with self.subTest(day=day):
                got = self.summary(day)
                check_smp(self, got["smp"], FOLDER, D(day))
                check_weather(self, got["weather"], FOLDER, D(day))
        self.assertIsNone(self.summary("2023-11-01")["smp"]["prev"])  # 03 첫날
        irradiance = self.summary("2024-03-05")["weather"]["fields"]["irradiance_mj"]
        self.assertEqual(irradiance, {"value": None, "reason": "before_observation"})
        irradiance = self.summary("2024-11-19")["weather"]["fields"]["irradiance_mj"]
        self.assertEqual(irradiance, {"value": None, "reason": "missing"})

    def test_after_cap_rejected(self):
        with self.assertRaises(self.repo.DashboardRequestError) as err:
            self.summary("2026-09-01")
        self.assertEqual(err.exception.code, "out_of_range")


if __name__ == "__main__":
    unittest.main()
