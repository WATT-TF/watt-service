"""홈 요약 읽기(`repository.get_dashboard_summary`) — DB 없이 가짜 연결로 응답 모양·규칙을 확인한다(값은 지어낸 값).

실제 PG16(리플레이·비상 경로 두 경로)은 data/db/test_replay_home_db.py·test_db_home_summary_load.py.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from watt_data.db import repository
from watt_data.db.home_summary import sql

D = date.fromisoformat
CONTRACT = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달/contract/dashboard_summary_fake.json"
HOURS = list(range(1, 25))
VALUES = [Decimal(100 + h) for h in HOURS]
VALUES[8] = VALUES[13] = Decimal("150.5")  # 최고 동률 2개(정산시간 9·14)
VALUES[4] = Decimal("90")  # 최저(정산시간 5)


class FakeConn:
    def __init__(self, row):
        self.row, self.sql, self.params = row, None, None

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql_text, params):
        self.sql, self.params = sql_text, params

    def fetchone(self):
        return self.row


def row(
    day="2025-06-15",
    *,
    public_until="2025-06-15",
    smp=True,
    prev=Decimal("120.25"),
    weather=True,
    irradiance=Decimal("18.5"),
    irr_hours=13,
    last="2025-06-15",
):
    weather_values = (Decimal("21.4"), Decimal("27"), Decimal("16.2"), Decimal("0"), Decimal("9.1"), irradiance)
    return (
        4,  # generation
        None,  # load_id
        D(public_until) + (D("2025-01-02") - D("2025-01-01")),
        D(public_until),
        D(day),
        "육지" if smp else None,
        Decimal("121.5") if smp else None,
        Decimal("110.75") if smp else None,
        prev,
        HOURS if smp else [],
        VALUES if smp else [],
        D(day) if weather else None,
        "235" if weather else None,
        *(weather_values if weather else (None,) * 6),
        irr_hours if weather else None,
        D(last) if last else None,
    )


def summary(r, **kw):
    return repository.get_dashboard_summary(FakeConn(r), **kw)


def test_same_shape_as_contract_example():
    """계약 예시(가짜 값)와 키가 같다. 예시의 기상은 no_data라 기상 키는 no_data 경우로 맞춘다."""
    example = json.loads(CONTRACT.read_text(encoding="utf-8"))
    got = summary(row(weather=False, day="2026-03-02", public_until="2026-03-02", last="2025-12-31"))
    assert set(got) == set(example) - {"_note"}
    assert set(got["data_basis"]) == set(example["data_basis"])
    assert set(got["smp"]) == set(example["smp"])
    assert set(got["smp"]["prev"]) == set(example["smp"]["prev"])
    assert set(got["smp"]["source"]) == set(example["smp"]["source"])
    assert set(got["weather"]) == set(example["weather"])
    assert got["weather"]["reason"] == "NO_WEATHER_2026" and got["weather"]["last_available"] == "2025-12-31"


def test_smp_card():
    smp = summary(row())["smp"]
    assert smp["status"] == "ok" and smp["date"] == "2025-06-15"
    assert smp["weekday_avg"] == {"value": 121.5, "column": "SMP_주간평균_07to18"}
    assert smp["kpx_weighted"] == {"value": 110.75, "column": "SMP_일가중평균_KPX"}
    assert smp["prev"] == {"date": "2025-06-14", "weekday_avg": 120.25, "diff": 1.25}
    assert smp["max"] == {"value": 150.5, "hours": [9, 14]}  # 동률이면 정산시간 전부
    assert smp["min"] == {"value": 90.0, "hours": [5]}
    assert [h["hour"] for h in smp["hourly"]] == HOURS  # 정산시간 1~24 그대로
    assert smp["source"]["replay_generation"] == 4 and smp["source"]["cap_applied"] is True


def test_no_previous_day():
    assert summary(row(prev=None))["smp"]["prev"] is None


def test_smp_no_data_is_status_not_error():
    got = summary(row(smp=False, prev=None))
    assert got["smp"]["status"] == "no_data" and got["smp"]["reason"] == "no_row"
    assert got["weather"]["status"] == "ok"  # 다른 카드는 그대로


def test_weather_card_and_reasons():
    fields = summary(row())["weather"]["fields"]
    assert fields["irradiance_mj"] == {"value": 18.5, "reason": None}
    assert fields["rain_mm"] == {"value": 0.0, "reason": None}  # 0은 값이다
    before = summary(row("2024-03-05", public_until="2024-03-05", irradiance=None, irr_hours=0))["weather"]
    assert before["fields"]["irradiance_mj"] == {"value": None, "reason": "before_observation"}
    partial = summary(row("2024-11-19", public_until="2024-11-19", irradiance=None, irr_hours=10))["weather"]
    assert partial["fields"]["irradiance_mj"] == {"value": None, "reason": "missing"}
    assert partial["station"] == "보령(235)"


def test_weather_missing_row_before_2026_is_no_row():
    got = summary(row(weather=False))["weather"]
    assert (got["status"], got["reason"], got["fields"]) == ("no_data", "no_row", None)


def test_default_date_is_public_until_and_later_date_rejected():
    conn = FakeConn(row())
    repository.get_dashboard_summary(conn)
    assert conn.params["day"] is None  # 생략하면 SQL 안에서 공개 상한
    with pytest.raises(repository.DashboardRequestError) as err:
        summary(row("2025-06-16", public_until="2025-06-15"))
    assert err.value.code == "out_of_range"


def test_replay_not_initialized():
    with pytest.raises(repository.ReplayNotInitializedError):
        summary(None)


def test_paths_read_the_right_tables():
    replay, normal = sql("replay"), sql("normal")
    assert "replay.v_clock" in replay and "provided." not in replay
    assert "replay." not in normal and normal.count("load_id = b.load_id") == 6  # 시간별 2·일 2·기상 2
    with pytest.raises(ValueError):
        repository.get_dashboard_summary(FakeConn(row()), mode="normal")  # load_id 필요
    with pytest.raises(ValueError):
        repository.get_dashboard_summary(FakeConn(row()), mode="off")
    got = repository.get_dashboard_summary(FakeConn(row()), mode="normal", load_id="L1")
    assert got["data_basis"]["mode"] == "normal"
