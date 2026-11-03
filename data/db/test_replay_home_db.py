"""홈 요약 × 리플레이 PG16 시험(P3-D06) — be 계정(watt_app)으로 리플레이 뷰를 읽는다.

scripts/replay_pg16_check.sh 가 test_replay_db.py 등 다음에 부른다(같은 임시 DB, reset으로 새 세대를 만들어 쓴다).
환경변수(없으면 건너뜀): REPLAY_TEST_REPLAY_URL, REPLAY_TEST_APP_URL, REPLAY_TEST_READONLY_URL, REPLAY_TEST_ADMIN_URL,
WATT_DATA_DIR(제공 00~04).

확인: 날짜를 생략하면 공개 상한(전일), 기준일·세대가 v_clock과 같음, SMP·기상 값 = 제공 CSV, 공개 상한 뒤 날짜 거부,
일사 관측 전·부분 관측일 사유, 2026년 기상 no_data(마지막 제공일 함께), 데이터 시작 전 날짜 no_data.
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

from watt_data.db.weather_supplement import SUPPLEMENT_ID  # noqa: E402

URLS = {k: os.environ.get(f"REPLAY_TEST_{k.upper()}_URL") for k in ("replay", "app", "readonly", "admin")}
READY = bool(psycopg and all(URLS.values()) and os.environ.get("WATT_DATA_DIR"))
D = date.fromisoformat


@unittest.skipUnless(READY, "REPLAY_TEST_*_URL·WATT_DATA_DIR·psycopg 필요(scripts/replay_pg16_check.sh)")
class ReplayHomeDbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from watt_data.db import repository
        from watt_data.replay import cli

        cls.cli, cls.repo = cli, repository
        cls.folder = os.environ["WATT_DATA_DIR"]
        cls.app = psycopg.connect(URLS["app"], autocommit=True)
        os.environ["WATT_REPLAY_DATABASE_URL"] = URLS["replay"]

    @classmethod
    def tearDownClass(cls):
        cls.app.close()

    def move(self, *argv):
        self.assertEqual(self.cli.main(list(argv)), 0, argv)

    def summary(self, day=None):
        return self.repo.get_dashboard_summary(self.app, day=day)

    def assert_basis(self, got):
        (clock,) = self.app.execute("SELECT replay_generation, as_of_date, public_until FROM replay.v_clock").fetchall()
        basis = got["data_basis"]
        self.assertEqual(
            (basis["replay_generation"], basis["as_of_date"], basis["public_until"]),
            (clock[0], clock[1].isoformat(), clock[2].isoformat()),
        )
        self.assertEqual(got["smp"]["source"]["replay_generation"], clock[0])
        return clock

    def test_01_irradiance_before_observation(self):
        self.move("reset", "--start", "2024-03-06")  # 공개 상한 03-05
        got = self.summary()
        self.assert_basis(got)
        self.assertEqual(got["requested_date"], "2024-03-05")  # 생략 = 공개 상한(전일)
        check_smp(self, got["smp"], self.folder, D("2024-03-05"))
        check_weather(self, got["weather"], self.folder, D("2024-03-05"))
        self.assertEqual(got["weather"]["fields"]["irradiance_mj"], {"value": None, "reason": "before_observation"})
        with self.assertRaises(self.repo.DashboardRequestError) as err:
            self.summary("2024-03-06")  # 공개 상한 뒤
        self.assertEqual(err.exception.code, "out_of_range")
        early = self.summary("2023-10-31")  # 리플레이는 데이터 시작(2023-11-01) 전을 공개하지 않는다
        self.assertEqual((early["smp"]["status"], early["weather"]["status"]), ("no_data", "no_data"))
        self.assertEqual(early["weather"]["reason"], "no_row")

    def test_02_partial_observation_day(self):
        self.move("advance", "--to", "2024-11-20")  # 공개 상한 11-19(낮 시간 일부 관측이 빠진 날)
        got = self.summary()
        self.assert_basis(got)
        check_smp(self, got["smp"], self.folder, D("2024-11-19"))
        check_weather(self, got["weather"], self.folder, D("2024-11-19"))
        self.assertEqual(got["weather"]["fields"]["irradiance_mj"], {"value": None, "reason": "missing"})
        past = self.summary("2024-06-03")  # 공개 상한 이전 날짜는 조회할 수 있다
        check_smp(self, past["smp"], self.folder, D("2024-06-03"))

    def test_03_no_weather_2026(self):
        self.move("reset", "--start", "2026-09-01")  # 끝까지 공개(공개 상한 2026-08-31)
        got = self.summary()
        self.assert_basis(got)
        self.assertEqual(got["requested_date"], "2026-08-31")
        check_smp(self, got["smp"], self.folder, D("2026-08-31"))
        weather = got["weather"]  # 02에 없는 2026년 = 기상청 API 보완값(DEC-20261103-01), 마지막 제공일은 02 기준
        self.assertEqual(
            (weather["status"], weather["reason"], weather["last_available"], weather["supplement"]["id"]),
            ("ok", None, "2025-12-31", SUPPLEMENT_ID),
        )
        check_weather(self, self.summary("2025-12-31")["weather"], self.folder, D("2025-12-31"))


if __name__ == "__main__":
    unittest.main()
