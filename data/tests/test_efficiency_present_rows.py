"""효율(kwh_per_mj·kwh_per_kw_mj): 그날 01 행이 있는 설비만 더한다 (합성 입력).

근거: 주최 측 회신 ①(2026-10-29, 있는 행만 더하고 행이 하나도 없는 날만 뺀다), 데이터사전 계산 관례
("결측 행은 합계에 0으로 포함, 행이 없는 날은 보간하지 않는다", "일사 결측일은 비율 계산에서 뺀다"), DEC-04 보완 8.
합성 데이터만 쓴다(공개 질문 원문·ID·정답값 없음).
"""

from __future__ import annotations

import pytest

from watt_data.query import registry
from watt_data.query.common import ToolResult
from watt_data.query.tools.daily_notes import NOTE_PARTIAL_DAY

IRR = "일사합_MJm2"
DAYS = ("2024-08-01", "2024-08-02", "2024-08-03")


def _row(facility_id, day, kwh, capacity):
    return f"{facility_id},이름,본부,지상형,{day},{capacity},{kwh},0.1,N,{kwh},"


@pytest.fixture
def frames(make_frames, weather_row):
    """XA(용량 100)는 사흘 모두 10, XB(용량 300)는 08-01·08-03만 60(08-02 행 없음). 일사는 매일 10."""
    rows = [_row("XA-PV01", day, "10", "100") for day in DAYS]
    rows += [_row("XB-PV01", day, "60", "300") for day in (DAYS[0], DAYS[2])]
    return make_frames(rows, weather_rows=[weather_row(day, {IRR: "10"}) for day in DAYS])


def _call(frames, tool, **args):
    args = {"start_date": DAYS[0], "end_date": DAYS[-1], "facility_ids": ["XA-PV01", "XB-PV01"], **args}
    result = registry.call(tool, args, frames)
    assert isinstance(result, ToolResult), result
    return result


def test_period_kwh_per_mj_adds_present_rows_and_counts_irradiance_once(frames):
    result = _call(frames, "get_capacity_factor", metric="kwh_per_mj")
    total = result.values[0]
    # (70 + 10 + 70) ÷ (10 + 10 + 10): XB 행이 없는 08-02도 그날을 통째로 빼지 않고 XA 10만 더한다
    assert total.value == pytest.approx(150 / 30) and total.observed_days == 3
    assert result.usage.excluded_days == ()
    assert "그날 01 행이 있는 설비만" in total.formula


def test_per_facility_value_does_not_drop_days_because_another_facility_is_missing(frames):
    result = _call(frames, "get_capacity_factor", metric="kwh_per_mj")
    ranked = {v.facility_id: (v.value, v.observed_days) for v in result.values if v.rank is not None}
    assert ranked["XA-PV01"] == (pytest.approx(30 / 30), 3)  # XB가 빠진 08-02도 XA 값에는 들어간다
    assert ranked["XB-PV01"] == (pytest.approx(120 / 20), 2)  # 분모는 XB 행이 있는 이틀의 일사만(120/30이 아니다)


@pytest.mark.parametrize(
    ("metric", "denominator", "capacity_clause"),
    [("kwh_per_mj", "일사", ""), ("kwh_per_kw_mj", "그 설비의 그날 설비용량 × 일사", ", 설비용량이 빈 행이 있는 날")],
)
def test_per_facility_formula_names_that_facilitys_days_as_denominator(frames, metric, denominator, capacity_clause):
    # 설비별 값은 그 설비 행이 있는 날만 분모에 넣는다. 그룹 문구로는 기준이 읽히지 않아 따로 적는다(DEC-04 보완 8)
    result = _call(frames, "get_capacity_factor", metric=metric)
    group, *facilities = result.values
    assert "대상 설비 행이 하나도 없는 날" in group.formula
    for value in facilities:
        assert value.formula.endswith(
            f" by 설비ID, 분자·분모 모두 그 설비 01 행이 있는 날만 더함(분모 = {denominator}, 빈 발전량은 0), "
            f"제외: 일사 결측·0인 날, 그 설비 행이 없는 날{capacity_clause}"
        )


def test_per_capacity_denominator_uses_only_the_capacity_of_facilities_with_rows(frames):
    result = _call(frames, "get_capacity_factor", metric="kwh_per_kw_mj")
    # 분자 150, 분모 (100+300)×10 + 100×10 + (100+300)×10 = 9000 (08-02는 행이 있는 XA 용량만)
    assert result.values[0].value == pytest.approx(150 / 9000)
    assert "분모 용량 = 행이 있는 설비의 그날 설비용량" in result.values[0].formula
    assert any("행이 있는 설비만 더해" in note for note in result.notes)


@pytest.mark.parametrize(("metric", "expected"), [("kwh_per_mj", 10 / 10), ("kwh_per_kw_mj", 10 / (100 * 10))])
def test_ranking_keeps_a_day_with_a_missing_facility_and_names_it(frames, metric, expected):
    result = _call(frames, "get_daily_ranking", metric=metric, order="bottom", n=1)
    row = result.values[0]
    assert (row.label, row.value, row.missing_facilities) == ("2024-08-02", pytest.approx(expected), ("XB-PV01",))
    assert NOTE_PARTIAL_DAY in result.notes
