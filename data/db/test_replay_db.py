"""리플레이 DB 시험 — PostgreSQL 16 필요. 보통 scripts/replay_pg16_check.sh 가 임시 컨테이너를 만들어 부른다.

환경변수(없으면 건너뜀): REPLAY_TEST_REPLAY_URL(watt_replay), REPLAY_TEST_APP_URL(watt_app),
REPLAY_TEST_READONLY_URL(watt_readonly), REPLAY_TEST_ADMIN_URL(관리자), WATT_DATA_DIR(제공 00~04).
시험은 순서대로 한 DB 상태를 이어 쓴다(test_01 → test_09). replay_schema.sql 을 적용한 빈 replay 스키마에서 시작한다.
확인: 초기화 전 거부, reset·advance 결과, 같은 목표 재실행 중복 0, 뒤로 가기 거부, 실패한 날 롤백과 이어 하기,
잠금 사용 중 거부, 파일 해시 다름 거부, watt_app·watt_readonly 뷰 읽기 성공·원본 표 읽기·쓰기 거부, 미래 날짜 노출 0,
알림 ID·감지 시각 유지, 새 세대 분리, 끝까지 진행한 알림 = 근거표 알림 5유형(효율 저하일은 detail까지).
"""

import json
import os
import sys
import time
import unittest
from datetime import date
from pathlib import Path

try:
    import psycopg
except ImportError:  # pragma: no cover
    psycopg = None

URLS = {k: os.environ.get(f"REPLAY_TEST_{k.upper()}_URL") for k in ("replay", "app", "readonly", "admin")}
READY = bool(psycopg and all(URLS.values()))
ALERTS_JSON = Path(__file__).resolve().parent.parent / "evidence" / "results" / "alerts.json"
D = date.fromisoformat


class Boom(RuntimeError):
    pass


@unittest.skipUnless(READY, "REPLAY_TEST_*_URL·psycopg 필요(scripts/replay_pg16_check.sh)")
class ReplayDbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from watt_data.replay import cli, runner, source, store

        cls.cli, cls.runner, cls.store = cli, runner, store
        cls.provided = source.load()
        cls.conn = psycopg.connect(URLS["replay"], autocommit=True)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def q(self, sql, args=(), url=None):
        if url is None:
            return self.conn.execute(sql, args).fetchall()
        with psycopg.connect(url, autocommit=True) as c:
            return c.execute(sql, args).fetchall()

    def cli_code(self, *argv):
        os.environ["WATT_REPLAY_DATABASE_URL"] = URLS["replay"]
        return self.cli.main(list(argv))

    def counts(self):
        tables = ("published_days", "generation_daily", "weather_daily", "smp_daily", "smp_hourly",
                  "integrated_daily", "alerts", "alert_days")  # fmt: skip
        return {t: self.q(f"SELECT count(*) FROM replay.{t}")[0][0] for t in tables}

    def alert(self, alert_id):
        rows = self.q(
            "SELECT period_start, period_end, affected_days, end_confirmed, detected_at, updated_at, detection_basis "
            "FROM replay.v_alerts WHERE alert_id = %s",
            (alert_id,),
        )
        return rows[0] if rows else None

    def test_01_before_reset(self):
        self.assertEqual(self.store.status(self.conn), {"mode": "replay", "initialized": False})
        self.assertEqual(self.cli_code("advance", "--to", "2024-12-16"), self.cli.EXIT_STATE)
        self.assertEqual(self.cli_code("reset", "--start", "2023-10-01"), self.cli.EXIT_STATE)  # 범위 밖
        self.assertEqual(self.q("SELECT count(*) FROM replay.generations")[0][0], 0)

    def test_02_reset_and_advance(self):
        self.assertEqual(self.cli_code("reset", "--start", "2024-12-01"), 0)
        status = self.store.status(self.conn)
        self.assertEqual((status["replay_generation"], status["as_of_date"], status["public_until"]),
                         (1, "2024-12-01", "2024-11-30"))  # fmt: skip
        self.assertEqual(status["published_until"], "2024-11-30")
        self.assertIsNone(self.alert("MISSING_ROW-SB-PV01-2024-12-12"))
        self.assertEqual(self.cli_code("advance", "--to", "2024-12-16"), 0)
        start, end, days, confirmed, detected, updated, basis = self.alert("MISSING_ROW-SB-PV01-2024-12-12")
        self.assertEqual(
            (start, end, days, confirmed, basis), (D("2024-12-12"), D("2024-12-15"), 4, False, "replay_advance")
        )
        self.assertLess(detected, updated)  # 12-12에 만들고 12-13~15에 늘림
        type(self).first_detected = detected
        # 리셋 때 만든 알림은 replay_reset (예: 2024-08-07~08 행 누락)
        self.assertEqual(self.alert("MISSING_ROW-SB-PV01-2024-08-07")[2:4], (2, True))
        self.assertEqual(self.alert("MISSING_ROW-SB-PV01-2024-08-07")[6], "replay_reset")

    def test_03_same_target_is_noop(self):
        before = self.counts()
        self.assertEqual(self.cli_code("advance", "--to", "2024-12-16"), 0)
        self.assertEqual(self.counts(), before)
        self.assertEqual(self.cli_code("advance", "--to", "2024-12-10"), self.cli.EXIT_STATE)  # 뒤로 가기
        self.assertEqual(self.counts(), before)

    def test_04_failed_day_rolls_back_and_resumes(self):
        def explode(day):
            if day == D("2024-12-18"):
                raise Boom("시험용 실패")

        with self.assertRaises(Boom):
            self.runner.advance(self.conn, self.provided, D("2024-12-20"), on_day=explode)
        status = self.store.status(self.conn)
        self.assertEqual((status["as_of_date"], status["public_until"]), ("2024-12-18", "2024-12-17"))
        self.assertEqual(status["last_run"]["status"], "failed")
        self.assertEqual(status["last_run"]["days_done"], 2)
        self.assertEqual(
            self.q('SELECT max("일자") FROM replay.generation_daily WHERE generation = 1')[0][0], D("2024-12-17")
        )
        self.assertEqual(self.cli_code("advance", "--to", "2024-12-20"), 0)
        status = self.store.status(self.conn)
        self.assertEqual((status["last_run"]["from_as_of"], status["last_run"]["days_done"]), ("2024-12-18", 2))
        start, end, days, confirmed, detected, *_ = self.alert("MISSING_ROW-SB-PV01-2024-12-12")
        self.assertEqual((start, end, days, confirmed), (D("2024-12-12"), D("2024-12-17"), 6, True))
        self.assertEqual(detected, self.first_detected)  # 늘어나도 감지 시각·ID 그대로

    def test_05_lock_and_hash(self):
        with psycopg.connect(URLS["replay"], autocommit=True) as other:
            other.execute("SELECT pg_advisory_lock(87001402)")
            self.assertEqual(self.cli_code("advance", "--to", "2024-12-21"), self.cli.EXIT_LOCK)
            self.assertEqual(self.cli_code("reset", "--start", "2024-12-01"), self.cli.EXIT_LOCK)
        self.assertEqual(self.store.status(self.conn)["as_of_date"], "2024-12-20")
        original = self.q("SELECT source_sha256::text FROM replay.generations WHERE generation = 1")[0][0]
        self.q("UPDATE replay.generations SET source_sha256 = '{}' WHERE generation = 1 RETURNING 1")
        try:
            self.assertEqual(self.cli_code("advance", "--to", "2024-12-21"), self.cli.EXIT_STATE)
        finally:
            self.q(
                "UPDATE replay.generations SET source_sha256 = %s::jsonb WHERE generation = 1 RETURNING 1", (original,)
            )

    def test_06_reader_privileges(self):
        views = {r[0] for r in self.q("SELECT viewname FROM pg_views WHERE schemaname = 'replay'")}
        for role in ("app", "readonly"):
            url = URLS[role]
            self.assertEqual(self.q("SELECT public_until FROM replay.v_clock", url=url)[0][0], D("2024-12-19"))
            self.assertGreater(self.q("SELECT count(*) FROM replay.v_alerts", url=url)[0][0], 0)
            readable = self.q(
                "SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'replay'::regnamespace "
                "AND has_table_privilege(%s, c.oid, 'SELECT')",
                (f"watt_{role}",),
                url=URLS["admin"],
            )
            self.assertEqual({r[0] for r in readable}, views)  # 뷰만 읽는다
            for sql in (
                "SELECT count(*) FROM replay.generation_daily",
                "SELECT count(*) FROM replay.clock",
                "INSERT INTO replay.v_runs (generation, kind, from_as_of, target_as_of, status) "
                "VALUES (1, 'advance', '2024-12-20', '2024-12-21', 'done')",
                "UPDATE replay.clock SET as_of_date = as_of_date + 1",
                "DELETE FROM replay.alerts",
                "CREATE TABLE replay.x (i int)",
            ):
                with (
                    self.subTest(role=role, sql=sql),
                    psycopg.connect(url, autocommit=True) as c,
                    self.assertRaises(psycopg.errors.InsufficientPrivilege),
                ):
                    # watt_readonly 는 기본이 읽기 전용 트랜잭션이다. 풀고도 권한으로 막히는지 본다
                    c.execute("SET default_transaction_read_only = off")
                    c.execute(sql)

    def test_07_no_future_rows(self):
        public_until = self.store.read_clock(self.conn).public_until
        for table in ("generation_daily", "weather_daily", "smp_daily", "smp_hourly", "integrated_daily", "alert_days"):
            with self.subTest(table=table):
                (latest,) = self.q(f'SELECT max("일자") FROM replay.{table} WHERE generation = 1')[0]
                self.assertLessEqual(latest, public_until)
                (view_latest,) = self.q(f'SELECT max("일자") FROM replay.v_{table}', url=URLS["app"])[0]
                self.assertEqual(view_latest, latest)
        self.assertEqual(self.q("SELECT count(*) FROM replay.alerts WHERE period_end > %s", (public_until,))[0][0], 0)

    def test_08_new_generation(self):
        self.assertEqual(self.cli_code("reset", "--start", "2024-12-05"), 0)
        status = self.store.status(self.conn)
        self.assertEqual((status["replay_generation"], status["public_until"]), (2, "2024-12-04"))
        self.assertIsNone(self.alert("MISSING_ROW-SB-PV01-2024-12-12"))  # 새 세대에서는 아직 공개 전
        self.assertEqual(self.q("SELECT DISTINCT generation FROM replay.v_generation_daily", url=URLS["app"]), [(2,)])
        self.assertGreater(self.q("SELECT count(*) FROM replay.generation_daily WHERE generation = 1")[0][0], 0)

    def test_09_full_run_matches_evidence_alerts(self):
        start = time.monotonic()
        self.assertEqual(self.cli_code("advance", "--to", "2026-09-01"), 0)
        print(f"\n  2024-12-05 → 2026-09-01 advance {time.monotonic() - start:.1f}s", file=sys.stderr)
        start = time.monotonic()
        self.assertEqual(self.cli_code("reset", "--start", "2026-09-01"), 0)
        print(f"  reset --start 2026-09-01 {time.monotonic() - start:.1f}s", file=sys.stderr)
        static = {
            a["알림ID"]: (D(a["시작"]), D(a["종료"]), a["일수"], [D(x) for x in a["해당일자"]])
            for a in json.loads(ALERTS_JSON.read_text(encoding="utf-8"))
            if a["유형코드"] != "SOURCE_MISMATCH"
        }
        low_eff = {
            a["알림ID"]: a["detail"]
            for a in json.loads(ALERTS_JSON.read_text(encoding="utf-8"))
            if a["유형코드"] == "LOW_EFFICIENCY"
        }
        self.assertEqual(len(low_eff), 10)
        for generation in (2, 3):  # 하루씩 진행한 세대 · 한 번에 채운 세대
            with self.subTest(generation=generation):
                rows = self.q(
                    'SELECT a.alert_id, a.period_start, a.period_end, a.affected_days, array_agg(d."일자" ORDER BY d."일자") '
                    "FROM replay.alerts a JOIN replay.alert_days d USING (generation, alert_id) "
                    "WHERE a.generation = %s GROUP BY 1, 2, 3, 4",
                    (generation,),
                )
                self.assertEqual({r[0]: (r[1], r[2], r[3], list(r[4])) for r in rows}, static)
                details = dict(
                    self.q("SELECT alert_id, detail FROM replay.alerts WHERE generation = %s AND type = 'LOW_EFFICIENCY'",
                           (generation,))
                )  # fmt: skip
                self.assertEqual(details, low_eff)
