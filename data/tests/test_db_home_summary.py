"""홈 요약 읽기(`repository.get_dashboard_summary`) — DB 없이 가짜 연결로 응답 모양·규칙을 확인한다(값은 지어낸 값).

실제 PG16(리플레이·비상 경로 두 경로)은 data/db/test_replay_home_db.py·test_db_home_summary_load.py.
"""

from __future__ import annotations

import csv
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from watt_data.db import repository
from watt_data.db.home_summary import WEATHER_FIELDS, sql
from watt_data.db.weather_supplement import FILE as SUPPLEMENT
from watt_data.db.weather_supplement import SUPPLEMENT_ID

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
    """계약 예시(가짜 값)와 키가 같다. 예시의 기상은 2026년 API 보완 카드라 같은 경우로 맞춘다."""
    example = json.loads(CONTRACT.read_text(encoding="utf-8"))
    got = summary(row(weather=False, day="2026-03-02", public_until="2026-03-02", last="2025-12-31"))
    assert set(got) == set(example) - {"_note"}
    assert set(got["data_basis"]) == set(example["data_basis"])
    assert set(got["smp"]) == set(example["smp"])
    assert set(got["smp"]["prev"]) == set(example["smp"]["prev"])
    assert set(got["smp"]["source"]) == set(example["smp"]["source"])
    assert set(got["weather"]) == set(example["weather"])
    assert set(got["weather"]["supplement"]) == set(example["weather"]["supplement"])
    assert got["calc_version"] == example["calc_version"]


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
    assert got["supplement"] is None  # 2025년 이전은 보완하지 않는다


def _supplement_rows() -> dict[str, dict]:
    with SUPPLEMENT.open(encoding="utf-8", newline="") as f:
        return {r["일자"]: r for r in csv.DictReader(f)}


def test_supplement_file_covers_2026_to_data_end():
    days = sorted(_supplement_rows())
    assert (days[0], days[-1], len(days)) == ("2026-01-01", "2026-08-31", 243)  # 날짜 빠짐 없음
    assert all(c in next(iter(_supplement_rows().values())) for _, c in WEATHER_FIELDS)


def test_provided_row_has_no_supplement():
    assert summary(row())["weather"]["supplement"] is None


def test_2026_without_02_row_uses_api_supplement():
    """02에 없는 2026년 날짜 = 보완값 그대로(파일 값과 같음) + 출처. 마지막 제공일은 제공 02 기준 그대로."""
    got = summary(row(weather=False, day="2026-08-31", public_until="2026-08-31", last="2025-12-31"))["weather"]
    src = _supplement_rows()["2026-08-31"]
    assert (got["status"], got["reason"], got["last_available"]) == ("ok", None, "2025-12-31")
    for key, column in WEATHER_FIELDS:
        want = float(src[column]) if src[column] else None
        assert got["fields"][key]["value"] == want, key
    sup = got["supplement"]
    assert sup["id"] == SUPPLEMENT_ID and "제공 데이터 아님" in sup["label"]
    assert sup["observed_hours"] == int(src["관측시간수"])


def test_supplement_reports_missing_hours():
    day, src = next((d, r) for d, r in _supplement_rows().items() if r["API누락시각"])
    got = summary(row(weather=False, day=day, public_until=day, last="2025-12-31"))["weather"]
    assert got["supplement"]["missing_hours"] == src["API누락시각"].split(",")
    assert got["supplement"]["observed_hours"] == int(src["관측시간수"]) < 24


def test_2026_outside_supplement_stays_no_weather():
    got = summary(row(weather=False, day="2026-09-01", public_until="2026-09-01", last="2025-12-31"))["weather"]
    assert (got["status"], got["reason"], got["supplement"]) == ("no_data", "NO_WEATHER_2026", None)


def test_supplement_stays_out_of_grading_and_reports():
    """보완값은 홈 카드 전용: 채점 경로(query)·보고서(report)·알림 근거(evidence)는 읽지 않는다(DEC-20261103-01)."""
    src = Path(__file__).resolve().parents[1] / "src/watt_data"
    for area in ("query", "report", "evidence"):
        for path in (src / area).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            assert "weather_supplement" not in text and "weather_2026_api" not in text, path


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
