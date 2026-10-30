"""query/compare.py: 파생 차이·비율(DEC-20261030-01, M3)과 호출의 대표 값 (합성 입력)."""

from __future__ import annotations

import pytest

from watt_data.query import registry
from watt_data.query.common import ToolResult, ValueRow
from watt_data.query.compare import compare, representative

IRR, TEMP = "일사합_MJm2", "평균기온_C"
JUL = {"start_date": "2024-07-01", "end_date": "2024-07-31"}
AUG = {"start_date": "2024-08-01", "end_date": "2024-08-31"}


def _row(facility_id, day, kwh):
    return f"{facility_id},이름,본부,지상형,{day},100,{kwh},0.1,N,{kwh},"


@pytest.fixture
def frames(make_frames, weather_row):
    """XA·XB 7월 하루 10씩, 8월 하루 30씩(두 날). 일사 7월 5·8월 10, 평균기온 7월 0·8월 20."""
    days = {"2024-07-15": "10", "2024-07-16": "10", "2024-08-15": "30", "2024-08-16": "30"}
    rows = [_row(f, d, kwh) for f in ("XA-PV01", "XB-PV01") for d, kwh in days.items()]
    weather = [
        weather_row(d, {IRR: "5" if d < "2024-08" else "10", TEMP: "0" if d < "2024-08" else "20"}) for d in days
    ]
    return make_frames(rows, weather_rows=weather)


def _call(frames, tool, **args) -> ToolResult:
    result = registry.call(tool, args, frames)
    assert isinstance(result, ToolResult), result
    return result


def test_representative_is_the_first_whole_period_row_without_facility_or_rank(frames):
    # 발전량은 기간 합계·설비 순위·일 평균을 낸다 → 기간 합계(일 평균도 기간 전체지만 첫 행이 아니다)
    result = _call(frames, "get_generation", facility_ids=["XA-PV01", "XB-PV01"], **JUL)
    row = representative(result)
    assert row is not None and (row.label, row.value, row.facility_id) == ("기간 합계", 40.0, None)


def test_calls_without_a_representative_value_are_not_compared(frames):
    # 여러 달 월별 시계열(달마다 행)과 순위(순위 있는 행)는 대표 값이 없다(#46 리뷰: 첫 달만 비교되던 문제)
    monthly = _call(frames, "get_monthly_series", metric="발전량", start_date="2024-07-01", end_date="2024-08-31")
    ranking = _call(frames, "get_daily_ranking", metric="발전량", order="top", n=2, **JUL)
    assert representative(monthly) is None and representative(ranking) is None
    one_month = _call(frames, "get_monthly_series", metric="발전량", **JUL)
    assert representative(one_month) is not None  # 한 달짜리는 그 달 값이 기간 전체다


def test_one_month_series_of_different_months_are_not_compared(frames):
    # 행 이름이 달 이름("2024-07"·"2024-08")이라 이름이 달라 비교하지 않는다(같은 달·다른 설비만 비교된다)
    jul = representative(_call(frames, "get_monthly_series", metric="발전량", **JUL))
    aug = representative(_call(frames, "get_monthly_series", metric="발전량", **AUG))
    assert jul is not None and aug is not None and (jul.label, aug.label) == ("2024-07", "2024-08")
    assert compare(jul, aug) == ()


def test_max_and_min_are_the_only_candidate_even_though_their_period_is_one_day(frames):
    # 최댓값·최솟값 행의 기간은 그 값이 나온 하루다. 후보가 그 행 하나뿐이면 대표 값이다(#46의 지금 동작 유지)
    jul = representative(_call(frames, "get_weather", metric="일사량", aggregation="max", **JUL))
    aug = representative(_call(frames, "get_weather", metric="일사량", aggregation="max", **AUG))
    assert jul is not None and aug is not None and jul.period_start == jul.period_end
    assert [(d.kind, d.value) for d in compare(jul, aug)] == [
        ("difference", 5.0),
        ("ratio", pytest.approx(2.0)),
        ("ratio", pytest.approx(0.5)),
    ]
    cond = _call(
        frames,
        "get_conditional_summary",
        target_metric="발전량",
        aggregation="max",
        facility_ids=["XA-PV01"],
        condition_metric="일사량",
        operator=">=",
        threshold=1,
        **JUL,
    )
    row = representative(cond)  # 일수 행(조건 만족 일수 등)은 후보가 아니다
    assert row is not None and row.unit == "kWh" and row.value == 10.0


def test_difference_is_absolute_and_ratios_go_both_ways(frames):
    aug = representative(_call(frames, "get_generation", facility_ids=["XA-PV01"], **AUG))
    jul = representative(_call(frames, "get_generation", facility_ids=["XA-PV01"], **JUL))
    assert aug is not None and jul is not None
    # 앞 호출(a) = 8월 60, 뒤 호출(b) = 7월 20 → 차이 |20 − 60| = 40, 큰 쪽은 a
    derived = compare(aug, jul)
    assert [(d.kind, d.value, d.unit, d.larger, d.numerator) for d in derived] == [
        ("difference", 40.0, "kWh", "a", None),
        ("ratio", pytest.approx(20 / 60), "배", None, "b"),
        ("ratio", pytest.approx(60 / 20), "배", None, "a"),
    ]


def test_zero_denominator_drops_only_that_ratio():
    zero, ten = ValueRow("기간 합계", 0.0, "kWh", "sum"), ValueRow("기간 합계", 10.0, "kWh", "sum")
    derived = compare(zero, ten)
    assert [(d.kind, d.value, d.larger, d.numerator) for d in derived] == [
        ("difference", 10.0, "b", None),
        ("ratio", 0.0, None, "a"),
    ]


def test_celsius_has_no_ratio(frames):
    jul = representative(_call(frames, "get_weather", metric="평균기온", aggregation="mean", **JUL))
    aug = representative(_call(frames, "get_weather", metric="평균기온", aggregation="mean", **AUG))
    assert jul is not None and aug is not None
    assert [(d.kind, d.value, d.unit) for d in compare(jul, aug)] == [("difference", 20.0, "°C")]
    irr = [representative(_call(frames, "get_weather", metric="일사량", aggregation="sum", **p)) for p in (JUL, AUG)]
    assert irr[0] is not None and irr[1] is not None
    assert [d.unit for d in compare(irr[0], irr[1])] == ["MJ/m2", "배", "배"]


def test_different_name_or_unit_is_not_compared():
    total, mean = ValueRow("기간 합계", 10.0, "kWh", "sum"), ValueRow("일 평균", 5.0, "kWh", "mean")
    assert compare(total, mean) == ()
    assert compare(total, ValueRow("기간 합계", 10.0, "원", "sum")) == ()
