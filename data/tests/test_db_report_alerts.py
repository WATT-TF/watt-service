"""운영보고서용 리플레이 알림 읽기(`repository.get_replay_report_alerts`) — DB 없이 가짜 연결로 확인한다.

실제 PG16 리플레이에서 진행 중 알림을 과거 종료일로 자르는 시험은 data/db/test_replay_report_db.py(replay_pg16_check.sh).
"""

from __future__ import annotations

import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from watt_data.db import repository
from watt_data.db.report_alerts import SQL
from watt_data.evidence.alert_query import EvidenceIntegrityError
from watt_data.report import ALERT_RULE_VERSION, build_report_body

D = date.fromisoformat


class FakeConn:
    def __init__(self, rows):
        self.rows, self.sql = rows, None

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params):
        self.sql = sql

    def fetchall(self):
        return self.rows


CLOCK = (3, D("2024-05-14"), D("2024-05-13"))


def test_reads_views_only_in_one_statement():
    conn = FakeConn([(*CLOCK, None, None, None, None)])
    repository.get_replay_report_alerts(conn)
    assert conn.sql == SQL
    assert {"replay.v_clock", "replay.v_alert_days", "replay.v_alerts"} <= set(SQL.split())
    assert "replay.alerts " not in SQL and "replay.alert_days " not in SQL  # 원본 표는 watt_app이 못 읽는다


def test_not_initialized():
    with pytest.raises(repository.ReplayNotInitializedError):
        repository.get_replay_report_alerts(FakeConn([]))


def test_clock_without_alerts():
    got = repository.get_replay_report_alerts(FakeConn([(*CLOCK, None, None, None, None)]))
    assert (got.as_of_date, got.public_until) == (D("2024-05-14"), D("2024-05-13"))
    snap = got.snapshot
    assert (snap.source, snap.load_id, snap.replay_generation, snap.rule_version, snap.days) == (
        "replay",
        None,
        3,
        ALERT_RULE_VERSION,
        (),
    )


def test_alert_days_become_snapshot():
    rows = [
        (*CLOCK, "ZERO_GEN-SB-PV01-2024-05-09", "ZERO_GEN", "SB-PV01", D("2024-05-09")),
        (*CLOCK, "ZERO_GEN-SB-PV01-2024-05-09", "ZERO_GEN", "SB-PV01", D("2024-05-10")),
    ]
    snap = repository.get_replay_report_alerts(FakeConn(rows)).snapshot
    assert [(d.alert_id, d.type, d.facility_id, d.day) for d in snap.days] == [
        ("ZERO_GEN-SB-PV01-2024-05-09", "ZERO_GEN", "SB-PV01", D("2024-05-09")),
        ("ZERO_GEN-SB-PV01-2024-05-09", "ZERO_GEN", "SB-PV01", D("2024-05-10")),
    ]


def test_alert_day_without_alert_is_integrity_error():
    with pytest.raises(EvidenceIntegrityError):
        repository.get_replay_report_alerts(FakeConn([(*CLOCK, "X", None, None, D("2024-05-09"))]))


def test_snapshot_feeds_report_and_clips_ongoing_alert(report_dir):
    """공개 상한 05-13까지 이어진 알림을 05-06~12 주간 보고서에 넣으면 종료일 05-12로 잘린다."""
    alert_id = "ZERO_GEN-BR-PV01-2024-05-11"
    rows = [(*CLOCK, alert_id, "ZERO_GEN", "BR-PV01", D(f"2024-05-{n}")) for n in (11, 12, 13)]
    got = repository.get_replay_report_alerts(FakeConn(rows))
    doc = build_report_body(
        "weekly", "2024-05-06", mode="replay", as_of=got.as_of_date, alerts=got.snapshot, data_dir=report_dir
    )
    assert doc["basis"]["data_until"] == "2024-05-13"
    assert doc["basis"]["alerts"]["replay_generation"] == 3
    assert doc["basis"]["alerts"]["rule_version"] == ALERT_RULE_VERSION
    item = next(a for a in doc["checks"]["alerts"]["items"] if a["alert_id"] == alert_id)
    assert (item["end"], item["days_in_period"], item["days_total"]) == ("2024-05-12", 2, 2)


def test_repository_import_stays_light():
    """repository import는 data/src만으로 된다(pg16_check.sh 9단계: psycopg만 있는 venv). 보고서 패키지는 함수 안에서 불러온다."""
    src = Path(__file__).resolve().parents[1] / "src"
    probe = (
        f"import sys; sys.path.insert(0, {str(src)!r}); import watt_data.db.repository; "
        "print(sorted(m for m in ('watt_contracts', 'jsonschema', 'watt_data.report') if m in sys.modules))"
    )
    out = subprocess.run(
        [sys.executable, "-S", "-c", probe], capture_output=True, text=True, check=True
    )  # -S: 설치 패키지 없이
    assert out.stdout.strip() == "[]"


def test_monitoring_load_rule_check():
    """비상 경로 적재본: 근거 빌드에 지금 효율 저하일 규칙 버전이 있어야 보고서를 만든다(#63 전 빌드에는 키가 없다)."""
    import json

    info = json.loads(
        (Path(__file__).resolve().parents[1] / "evidence/results/build_info.json").read_text(encoding="utf-8")
    )
    assert repository.monitoring_load_supports_report(info) is True  # 저장소의 현재 근거 빌드
    old = {k: v for k, v in info.items() if k != "low_efficiency"}
    assert repository.monitoring_load_supports_report(old) is False
    assert repository.monitoring_load_supports_report({**info, "low_efficiency": {"rule_version": "v0"}}) is False
    assert repository.monitoring_load_supports_report(None) is False
