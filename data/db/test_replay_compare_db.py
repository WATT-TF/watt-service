"""리플레이 알림 상세 비교 × PG16 시험(P3-D08) — be 계정(watt_app)으로 리플레이 뷰를 읽는다.

scripts/replay_pg16_check.sh 가 test_replay_db.py 등 다음에 부른다(같은 임시 DB, reset으로 새 세대를 만들어 쓴다).
환경변수(없으면 건너뜀): REPLAY_TEST_REPLAY_URL, REPLAY_TEST_APP_URL, REPLAY_TEST_READONLY_URL, REPLAY_TEST_ADMIN_URL,
WATT_DATA_DIR(제공 00~04).

이 임시 DB에는 일반 모드 적재(provided.facilities)가 없다. 00 설비 마스터는 제공 파일에서 읽고,
리플레이 세대의 00 해시와 같은지만 확인한다(적재본 읽기·해시 대조는 data/tests/test_db_replay_compare.py).

확인
- (가) 반환의 세대·기준일·공개 상한 = v_clock, 응답 안 모든 날짜 <= 공개 상한
- (다) 진행 중 알림(SB-PV01 2024-12-12~ 행 없음, 공개 상한 12-16): 이후 구간 0일, 공개 전 7일
- 공개 뷰로 만든 비교 = 같은 알림을 제공 CSV(상한까지)로 만든 비교
- (나) 끝(2026-09-01)까지 진행: 정적 근거표에도 있는 알림 전부, 비교 3종이 일반 모드(파일 기반 비교 함수)와 같다
"""

import hashlib
import os
import re
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

try:
    import psycopg
except ImportError:  # pragma: no cover
    psycopg = None

URLS = {k: os.environ.get(f"REPLAY_TEST_{k.upper()}_URL") for k in ("replay", "app", "readonly", "admin")}
READY = bool(psycopg and all(URLS.values()) and os.environ.get("WATT_DATA_DIR"))
CASE = "MISSING_ROW-SB-PV01-2024-12-12"


def dates_in(value):
    if isinstance(value, dict):
        return [d for v in value.values() for d in dates_in(v)]
    if isinstance(value, list):
        return [d for v in value for d in dates_in(v)]
    return [value] if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else []


@unittest.skipUnless(READY, "REPLAY_TEST_*_URL·WATT_DATA_DIR·psycopg 필요(scripts/replay_pg16_check.sh)")
class ReplayCompareDbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from watt_data.db import replay_compare, repository
        from watt_data.evidence import alert_compare
        from watt_data.evidence.provided import load_master, load_provided_daily
        from watt_data.replay import cli

        cls.cli, cls.repo, cls.rc, cls.ac = cli, repository, replay_compare, alert_compare
        folder = Path(os.environ["WATT_DATA_DIR"])
        master_path = folder / replay_compare.MASTER_FILE
        cls.master_sha = hashlib.sha256(master_path.read_bytes()).hexdigest()
        cls.master = load_master(master_path)
        cls.f01 = load_provided_daily(folder / alert_compare.INPUT_FILES[1])
        cls.app = psycopg.connect(URLS["app"], autocommit=True)
        os.environ["WATT_REPLAY_DATABASE_URL"] = URLS["replay"]

    @classmethod
    def tearDownClass(cls):
        cls.app.close()

    def move(self, *argv):
        self.assertEqual(self.cli.main(list(argv)), 0, argv)

    def fake_master(self, conn, load_id, replay_sha):
        self.assertEqual(replay_sha, self.master_sha)  # 리플레이 세대를 만든 00 = 제공 파일
        return self.master

    def compare(self, alert_id):
        with mock.patch.object(self.rc, "_master", self.fake_master):
            return self.repo.get_replay_alert_comparisons(self.app, alert_id, load_id="test-file-master")

    def clock(self):
        (row,) = self.app.execute("SELECT replay_generation, as_of_date, public_until FROM replay.v_clock").fetchall()
        return row

    def replay_alert(self, alert_id):
        (a,) = self.app.execute(
            "SELECT alert_id, type, type_label, level, facility_id, facility_name, period_start, period_end "
            "FROM replay.v_alerts WHERE alert_id = %s",
            (alert_id,),
        ).fetchall()
        days = [r[0].isoformat() for r in self.app.execute(
            'SELECT "일자" FROM replay.v_alert_days WHERE alert_id = %s ORDER BY 1', (alert_id,)
        ).fetchall()]  # fmt: skip
        keys = ("알림ID", "유형코드", "유형", "구분", "설비ID", "설비명")
        return {**dict(zip(keys, a[:6])), "시작": a[6].isoformat(), "종료": a[7].isoformat(), "해당일자": days}

    def test_01_ongoing_alert_after_segment_is_unpublished(self):
        self.move("reset", "--start", "2024-12-15")
        self.move("advance", "--to", "2024-12-17")  # 공개 상한 12-16, 알림은 아직 진행 중
        got = self.compare(CASE)
        clock = self.clock()
        self.assertEqual((got["generation"], got["as_of_date"], got["public_until"]), clock)
        pu = clock[2].isoformat()
        parts = {k: got[k] for k in ("before_after", "previous_same_length", "peers_same_day")}
        self.assertLessEqual(max(dates_in(parts)), pu)

        after = next(s for s in got["before_after"]["segments"] if s["name"] == "after")
        self.assertEqual((after["calendar_days"], after["unpublished_days"], after["sum_kwh"]), (0, 7, None))
        event = next(s for s in got["before_after"]["segments"] if s["name"] == "event")
        self.assertEqual((event["start"], event["end"], event["status_counts"]), ("2024-12-12", pu, {"행 없음": 5}))

        # 공개 뷰로 만든 비교 = 제공 CSV(공개 상한까지)로 만든 비교
        csv = {k: r for k, r in self.f01.items() if k[1] <= pu}
        want = self.rc.comparisons_from(self.replay_alert(CASE), self.master, csv, pu)
        self.assertEqual(parts, want)

    def test_02_full_replay_matches_general_mode(self):
        self.move("reset", "--start", "2026-09-01")  # 끝까지 공개
        pu = self.clock()[2].isoformat()
        static = self.ac.load_store()
        ids = [r[0] for r in self.app.execute("SELECT alert_id FROM replay.v_alerts ORDER BY 1").fetchall()]
        shared = [i for i in ids if i in static.by_id]
        self.assertGreaterEqual(len(shared), 29)  # 고정 4유형 29건은 정적 근거표와 같다(P3-D01)
        strip = self.rc._strip
        for alert_id in shared:
            with self.subTest(alert_id=alert_id):
                got = self.compare(alert_id)
                period = strip(self.ac.get_alert_period_comparison(alert_id, 7))
                want_after = period["segments"][2]
                if want_after["end"] <= pu:  # 이후 7일이 모두 공개됨 → 일반 모드와 같다
                    want_after["unpublished_days"] = 0
                else:  # 데이터 끝 근처 알림: 일반 모드는 상한 뒤 날을 행 없음·기간 밖으로 세고, 리플레이는 뺀다
                    late = [x["date"] for x in want_after["days"] if x["date"] > pu]
                    got_after = got["before_after"]["segments"][2]
                    self.assertEqual(got_after["unpublished_days"], len(late))
                    self.assertTrue(all(x["date"] <= pu for x in got_after["days"]))
                    period["segments"][2] = got_after
                period["limitations"] = [*period["limitations"], self.rc.REPLAY_LIMITATION]
                fac = period["facility"]
                fac["valid_to"] = fac["valid_to"] if fac["valid_to"] and fac["valid_to"] <= pu else None
                self.assertEqual(got["before_after"], period)

                a = static.by_id[alert_id]
                span = min(max((date.fromisoformat(a["종료"]) - date.fromisoformat(a["시작"])).days + 1, 1), 31)
                same = self.ac.get_alert_period_comparison(alert_id, span)
                self.assertEqual(got["previous_same_length"], {"window_days": span, "segment": same["segments"][0]})

                peers = strip(self.ac.get_alert_facility_comparison(alert_id))
                for f in peers["facilities"]:
                    f["valid_to"] = f["valid_to"] if f["valid_to"] <= pu else None
                self.assertEqual(got["peers_same_day"], peers)


if __name__ == "__main__":
    unittest.main()
