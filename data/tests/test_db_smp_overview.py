"""SMP 현황 읽기(`repository.get_smp_overview`) — DB 없이 가짜 연결로 응답 모양·인자·오류를 확인한다(값은 지어낸 값).

실제 PG16(리플레이)은 data/db/test_replay_smp_db.py.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from watt_data.db import repository
from watt_data.db.smp_overview import KINDS, SETTLEMENT_COLUMN, sql

D = date.fromisoformat
CONTRACT = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달/contract/smp_overview_fake.json"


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
    start="2025-06-01",
    end="2025-06-30",
    *,
    public_until="2025-06-30",
    values=True,
    prev=True,
    total=Decimal("1234567.5"),
    known=("F1", "F2"),
):
    first, last = D(start), D(end)
    span = [first + timedelta(n) for n in range((last - first).days + 1)]
    cur = [Decimal(100 + n % 7) for n in range(len(span))] if values else []
    prev_span = [d.replace(year=d.year - 1) for d in span]
    return (
        3,  # generation
        None,  # load_id
        D(public_until) + timedelta(1),
        D(public_until),
        first,
        last,
        prev_span[0],
        prev_span[-1],
        span if values else [],
        cur,
        prev_span if prev else [],
        [Decimal(95)] * len(prev_span) if prev else [],
        list(range(1, 25)) if values else [],
        [Decimal(90 + h) for h in range(1, 25)] if values else [],
        [len(span)] * 24 if values else [],
        total,
        len(span) if total is not None else 0,  # 정산에 쓴 날
        0,  # SMP 없어 뺀 날
        2,  # 발전량이 빈 행
        list(known),
    )


def overview(r, **kw):
    conn = FakeConn(r)
    return repository.get_smp_overview(conn, **kw), conn


def test_same_shape_as_contract_example():
    example = json.loads(CONTRACT.read_text(encoding="utf-8"))
    got, _ = overview(row())
    assert set(got) == set(example) - {"_note"}
    for key in ("data_basis", "request", "summary", "yoy", "settlement", "source"):
        assert set(got[key]) == set(example[key]), key
    for key in ("daily", "prev_daily", "monthly", "top5", "bottom5", "hourly"):
        assert set(got[key][0]) == set(example[key][0]), key
    assert set(got["summary"]["high"]) == set(example["summary"]["high"])
    assert got["calc_version"] == example["calc_version"]
    assert got["settlement"]["settlement_basis"] == example["settlement"]["settlement_basis"]


def test_ok_response():
    got, conn = overview(row(), smp_kind="kpx_weighted", start="2025-06-01", end="2025-06-30")
    assert got["status"] == "ok" and got["reason"] is None and got["unit"] == "원/kWh"
    assert got["request"] == {
        "smp_kind": "kpx_weighted",
        "column": "SMP_일가중평균_KPX",
        "start": "2025-06-01",
        "end": "2025-06-30",
        "facility_ids": None,
    }
    assert got["summary"]["observed_days"] == 30 and got["summary"]["missing_days"] == 0
    assert got["yoy"]["status"] == "ok" and got["yoy"]["start"] == "2024-06-01"
    assert [m["month"] for m in got["monthly"]] == ["2025-06"]
    assert len(got["daily"]) == 30 and len(got["top5"]) == 5 and len(got["hourly"]) == 24
    assert got["settlement"]["total_won"] == 1234567.5 and got["settlement"]["blank_generation_rows"] == 2
    assert got["source"] == {
        "mode": "replay",
        "replay_generation": 3,
        "load_id": None,
        "public_until": "2025-06-30",
        "cap_applied": True,
    }
    assert conn.params["start"] == D("2025-06-01") and conn.params["facilities"] is None
    assert '"SMP_일가중평균_KPX"' in conn.sql and "replay.v_smp_daily" in conn.sql


def test_settlement_always_uses_weekday_average_column():
    for kind in KINDS:
        assert f'p."{SETTLEMENT_COLUMN}"' in sql("replay", KINDS[kind])


def test_omitted_period_is_passed_as_null_for_sql_default():
    _, conn = overview(row())
    assert conn.params["start"] is None and conn.params["end"] is None
    assert "WHEN %(end)s::date IS NOT NULL THEN %(end)s::date" in conn.sql  # 끝을 주면 그대로
    assert "ELSE d.full_end END AS end_day" in conn.sql  # 둘 다 생략 = 최근 완료월
    assert "COALESCE(%(start)s::date, date_trunc('month', e.end_day)::date)" in conn.sql  # 시작 생략 = 끝 달 1일


def test_facility_ids_sorted_unique_and_unknown_rejected():
    got, conn = overview(row(), facility_ids=["F2", "F1", "F2"])
    assert conn.params["facilities"] == ["F1", "F2"] and got["settlement"]["facility_ids"] == ["F1", "F2"]
    with pytest.raises(repository.SmpOverviewRequestError) as err:
        overview(row(known=("F1",)), facility_ids=["F1", "F9"])
    assert err.value.code == "unknown_facility" and "F9" in str(err.value)


def test_no_data_is_status_not_error():
    got, _ = overview(row(values=False, prev=False, total=None))
    assert (got["status"], got["reason"], got["summary"]) == ("no_data", "no_row", None)
    assert got["daily"] == [] and got["hourly"] == [] and got["top5"] == []
    assert got["yoy"]["reason"] == "no_prev"
    assert got["settlement"]["status"] == "no_data" and got["settlement"]["total_won"] is None


def test_after_public_until_is_rejected():
    with pytest.raises(repository.SmpOverviewRequestError) as err:
        overview(row(end="2025-07-01", public_until="2025-06-30"), end="2025-07-01")
    assert err.value.code == "out_of_range"


def test_start_after_end_is_rejected():
    with pytest.raises(repository.SmpOverviewRequestError) as err:
        bad = row()[:4] + (D("2025-06-30"), D("2025-06-01")) + row()[6:]  # SQL은 받은 그대로 돌려준다
        overview(bad, start="2025-06-30", end="2025-06-01")
    assert err.value.code == "bad_period"


def test_before_data_start_is_out_of_range():
    with pytest.raises(repository.SmpOverviewRequestError) as err:
        overview(row(start="2023-10-31", end="2023-11-30"), start="2023-10-31", end="2023-11-30")
    assert err.value.code == "out_of_range" and "2023-11-01" in str(err.value)
    got, _ = overview(row(start="2023-11-01", end="2023-11-30"), start="2023-11-01", end="2023-11-30")
    assert got["status"] == "ok"  # 자료 첫날부터는 받는다


def test_start_after_public_until_is_out_of_range_not_bad_period():
    late = row()[:4] + (D("2025-07-01"), D("2025-06-30")) + row()[6:]  # 시작만 줌 → 끝 = 공개 상한
    with pytest.raises(repository.SmpOverviewRequestError) as err:
        overview(late, start="2025-07-01")
    assert err.value.code == "out_of_range"


def test_previous_year_ends_on_month_end_when_period_does():
    _, conn = overview(row())
    assert "THEN (date_trunc('month', b.end_day - interval '1 year') + interval '1 month')::date - 1" in conn.sql


def test_replay_not_initialized():
    with pytest.raises(repository.ReplayNotInitializedError):
        overview(None)


@pytest.mark.parametrize(
    "kw",
    [{"mode": "x"}, {"mode": "normal"}, {"smp_kind": "주간평균"}],
)
def test_bad_arguments(kw):
    with pytest.raises(ValueError):
        overview(row(), **kw)


def test_normal_mode_reads_active_load():
    _, conn = overview(row(), mode="normal", load_id="load_1")
    assert conn.params["load_id"] == "load_1" and "provided.smp_daily" in conn.sql
    assert "s.load_id = b.load_id" in conn.sql and "replay." not in conn.sql
