"""query/compare.py: 파생 차이·비율(DEC-20261030-01, M3)과 호출의 대표 값 (합성 입력)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from watt_data.query import registry
from watt_data.query.common import ToolResult, ValueRow
from watt_data.query.compare import (
    compare,
    derivable,
    member_mismatch,
    pair_derivable,
    representative,
    shortened,
)

IRR, TEMP = "일사합_MJm2", "평균기온_C"
SMP_COLUMNS = ("SMP_주간평균_07to18", "SMP_일가중평균_KPX", "SMP_단순평균", "SMP_최대", "SMP_최소")
BOTH = {"facility_ids": ["XA-PV01", "XB-PV01"]}
JUL = {"start_date": "2024-07-01", "end_date": "2024-07-31"}
AUG = {"start_date": "2024-08-01", "end_date": "2024-08-31"}


def _row(facility_id, day, kwh):
    return f"{facility_id},이름,본부,지상형,{day},100,{kwh},0.1,N,{kwh},"


@pytest.fixture
def frames(make_frames, weather_row, smp_row):
    """XA·XB 7월 하루 10씩, 8월 하루 30씩(두 날). 일사 7월 5·8월 10, 평균기온 7월 0·8월 20, SMP 그날 100."""
    days = {"2024-07-15": "10", "2024-07-16": "10", "2024-08-15": "30", "2024-08-16": "30"}
    rows = [_row(f, d, kwh) for f in ("XA-PV01", "XB-PV01") for d, kwh in days.items()]
    weather = [
        weather_row(d, {IRR: "5" if d < "2024-08" else "10", TEMP: "0" if d < "2024-08" else "20"}) for d in days
    ]
    smp = [smp_row(d, dict.fromkeys(SMP_COLUMNS, "100")) for d in days]
    return make_frames(rows, smp_rows=smp, weather_rows=weather)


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


# 도구 출력 순서 고정(대표 값 = "계산 기간 전체인 첫 후보"가 출력 순서에 기대므로). 순서가 바뀌면 이 표를 함께 고친다.
# (도구, 인자, 설비·순위 없는 값 행 이름의 출력 순서, 대표 값 이름 또는 None)
_COND = {"condition_metric": "일사량", "operator": ">=", "threshold": 1, "facility_ids": ["XA-PV01"]}
ORDER_TABLE = [
    ("get_generation", {**BOTH, **JUL}, ["기간 합계", "일 평균"], "기간 합계"),
    ("get_settlement", {**BOTH, **JUL}, ["기간 합계"], "기간 합계"),
    ("get_capacity_factor", {**BOTH, **JUL, "metric": "이용률"}, ["기간 평균 이용률"], "기간 평균 이용률"),
    ("get_capacity_factor", {**BOTH, **JUL, "metric": "kwh_per_mj"}, ["기간 kwh_per_mj"], "기간 kwh_per_mj"),
    ("get_capacity_factor", {**BOTH, **JUL, "metric": "kwh_per_kw_mj"}, ["기간 kwh_per_kw_mj"], "기간 kwh_per_kw_mj"),
    ("get_smp", {**JUL, "kind": "주간평균"}, ["기간 평균", "최고일", "최저일"], "기간 평균"),
    ("get_weather", {**JUL, "metric": "일사량", "aggregation": "sum"}, ["합계"], "합계"),
    ("get_weather", {**JUL, "metric": "일사량", "aggregation": "mean"}, ["평균"], "평균"),
    ("get_weather", {**JUL, "metric": "일사량", "aggregation": "max"}, ["최댓값"], "최댓값"),
    ("get_weather", {**JUL, "metric": "일사량", "aggregation": "min"}, ["최솟값"], "최솟값"),
    ("get_monthly_series", {**JUL, "metric": "발전량"}, ["2024-07", "최고 월", "최저 월"], "2024-07"),
    (
        "get_monthly_series",
        {"metric": "발전량", "start_date": "2024-07-01", "end_date": "2024-08-31"},
        ["2024-07", "2024-08", "최고 월", "최저 월", "기간 합계"],
        None,
    ),
    ("get_daily_ranking", {**JUL, "metric": "발전량", "order": "top", "n": 2}, [], None),
    (
        "get_conditional_summary",
        {**JUL, **_COND, "target_metric": "발전량", "aggregation": "sum"},
        ["합계", "조건 만족 일수", "조건 값이 있는 일수"],
        "합계",
    ),
    (
        "get_conditional_summary",
        {**JUL, **_COND, "target_metric": "발전량", "aggregation": "max"},
        ["최댓값", "조건 만족 일수", "조건 값이 있는 일수"],
        "최댓값",
    ),
]


@pytest.mark.parametrize(("tool", "args", "labels", "expected"), ORDER_TABLE)
def test_tool_output_order_and_representative_are_fixed(frames, tool, args, labels, expected):
    result = _call(frames, tool, **args)
    assert [v.label for v in result.values if v.facility_id is None and v.rank is None] == labels
    row = representative(result)
    assert (row.label if row else None) == expected


def test_order_table_covers_every_tool_with_a_period():
    declared = {d["function"]["name"] for d in registry.declarations()}
    with_period = {
        d["function"]["name"]
        for d in registry.declarations()
        if "start_date" in d["function"]["parameters"]["properties"]
    }
    assert with_period <= {tool for tool, *_ in ORDER_TABLE} and declared - with_period == {"list_facilities", "refuse"}


def _span(first: str, last: str) -> list[str]:
    start, end = date.fromisoformat(first), date.fromisoformat(last)
    return [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]


@pytest.fixture
def spans(make_frames, weather_row):
    """XA = 지원 범위 처음~끝 데이터(2023-11·2024-06~08·2026-08, 2024-07-15 하나 빠짐), XB = 2024-08만. 일사 2024-07-10부터.

    XA-PV02(가본부, 마스터 미등재·건물형)는 2024-08만 있다. 가본부 = XA-PV01·XA-PV02(BR-PV06·07이 2026-04부터인 것과 같은 경우).
    """
    xa = [d for d in _span("2023-11-01", "2023-11-30") + _span("2024-06-01", "2024-08-31") if d != "2024-07-15"]
    xa += _span("2026-08-01", "2026-08-31")
    august = _span("2024-08-01", "2024-08-31")
    rows = [_row("XA-PV01", d, "10") for d in xa] + [_row(f, d, "10") for f in ("XB-PV01", "XA-PV02") for d in august]
    weather = [weather_row(d, {IRR: "5"}) for d in _span("2024-07-10", "2024-08-31")]
    return make_frames(rows, weather_rows=weather)


def _short(frames, tool, start, end, **args) -> bool:
    return shortened(_call(frames, tool, start_date=start, end_date=end, **args), frames)


def test_clipped_at_either_end_of_the_supported_range_is_shortened(spans):
    xa = {"facility_ids": ["XA-PV01"]}
    assert _short(spans, "get_generation", "2023-10-01", "2023-11-30", **xa)  # 시작 쪽(지원 범위 2023-11-01부터)
    assert _short(spans, "get_generation", "2026-08-01", "2026-09-30", **xa)  # 끝 쪽(2026-08-31까지)
    assert not _short(spans, "get_generation", "2023-11-01", "2023-11-30", **xa)
    assert not _short(spans, "get_generation", "2026-08-01", "2026-08-31", **xa)


def test_month_length_and_a_missing_day_inside_are_not_shortened(spans):
    # 6월(30일)·7월(31일)은 둘 다 요청 기간 전체를 계산한다. 7월 15일 결측은 기간 중간이라 잘림이 아니다
    xa = {"facility_ids": ["XA-PV01"]}
    assert not _short(spans, "get_generation", "2024-06-01", "2024-06-30", **xa)
    assert not _short(spans, "get_generation", "2024-07-01", "2024-07-31", **xa)


def test_facility_whose_data_starts_inside_the_period_is_shortened(spans):
    # XB는 2024-08-01부터(BR-PV06·07의 2026-04-01부터와 같은 경우)
    assert _short(spans, "get_generation", "2024-07-01", "2024-08-31", facility_ids=["XB-PV01"])
    assert not _short(spans, "get_generation", "2024-08-01", "2024-08-31", facility_ids=["XB-PV01"])
    assert _short(spans, "get_generation", "2024-07-15", "2024-08-15", **BOTH)
    # 기간 전체에 데이터가 없어 뺀 설비(members.excluded)는 계산 기간이 아니라 설비 구성의 차이라 여기서 보지 않는다
    result = _call(spans, "get_generation", **BOTH, **JUL)
    assert result.members is not None and [e.facility_id for e in result.members.excluded] == ["XB-PV01"]
    assert not shortened(result, spans)


def test_metric_whose_data_starts_inside_the_period_is_shortened(spans):
    # 일사가 2024-07-10부터라 7월 효율·일사 조건 집계는 7월 전체를 계산하지 못한다(실제 데이터의 2024-03-07과 같은 경우)
    xa = {"facility_ids": ["XA-PV01"]}
    assert _short(spans, "get_capacity_factor", "2024-07-01", "2024-07-31", metric="kwh_per_mj", **xa)
    assert not _short(spans, "get_capacity_factor", "2024-08-01", "2024-08-31", metric="kwh_per_mj", **xa)
    cond = {**_COND, "target_metric": "발전량", "aggregation": "sum"}
    assert _short(spans, "get_conditional_summary", "2024-07-01", "2024-07-31", **cond)
    assert not _short(spans, "get_conditional_summary", "2024-08-01", "2024-08-31", **cond)


def test_weather_calls_and_shortened_calls_are_not_derivable(spans):
    # 결정 8: 기상 호출은 잘리지 않아도 파생하지 않는다(값 행은 그대로 figure가 된다). 결정 9: 잘린 호출도 파생하지 않는다
    weather = _call(spans, "get_weather", metric="일사량", aggregation="sum", **AUG)
    assert weather.values and not shortened(weather, spans) and not derivable(weather, spans)
    assert derivable(_call(spans, "get_generation", facility_ids=["XA-PV01"], **AUG), spans)
    assert not derivable(
        _call(spans, "get_generation", facility_ids=["XB-PV01"], start_date="2024-07-01", end_date="2024-08-31"), spans
    )


def test_same_request_with_a_facility_missing_on_one_side_is_not_derived(spans):
    # 결정 10: 가본부를 펼치면 7월은 XA-PV02가 빠지고(그 기간 데이터 없음) 8월은 들어간다 → 1기 합계 vs 2기 합계
    jul = _call(spans, "get_generation", facility_ids=["가본부"], **JUL)
    aug = _call(spans, "get_generation", facility_ids=["가본부"], **AUG)
    assert jul.members is not None and [e.facility_id for e in jul.members.excluded] == ["XA-PV02"]
    assert aug.members is not None and not aug.members.excluded
    assert derivable(jul, spans) and derivable(aug, spans)  # 호출마다는 잘리지 않았다(결정 9에는 걸리지 않는다)
    assert member_mismatch(jul, aug) and not pair_derivable(jul, aug, spans)
    # 같은 설비를 ID로 지명해도 같다(펼친 설비로 본다)
    ids = {"facility_ids": ["XA-PV01", "XA-PV02"]}
    named = [_call(spans, "get_generation", **ids, **period) for period in (JUL, AUG)]
    assert member_mismatch(*named) and not pair_derivable(*named, spans)


def test_different_requests_or_the_same_missing_facility_on_both_sides_are_derived(spans):
    # 설비를 다르게 고른 비교는 파생한다
    xa = _call(spans, "get_generation", facility_ids=["XA-PV01"], **AUG)
    xb = _call(spans, "get_generation", facility_ids=["XB-PV01"], **AUG)
    assert not member_mismatch(xa, xb) and pair_derivable(xa, xb, spans)
    # 6월·7월 모두 XA-PV02가 빠지면 넣은 설비가 같아 파생한다
    jun = _call(spans, "get_generation", facility_ids=["가본부"], start_date="2024-06-01", end_date="2024-06-30")
    jul = _call(spans, "get_generation", facility_ids=["가본부"], **JUL)
    assert jun.members is not None and jul.members is not None and jun.members.excluded == jul.members.excluded
    assert not member_mismatch(jun, jul) and pair_derivable(jun, jul, spans)
    # 설비를 받지 않는 도구(members 없음)는 해당하지 않는다
    weather = [_call(spans, "get_weather", metric="일사량", aggregation="sum", **p) for p in (JUL, AUG)]
    assert not member_mismatch(*weather)


def test_pair_derivable_also_needs_each_call_derivable(spans):
    # 짝 조건이 맞아도 한쪽이 잘렸거나(결정 9) 기상이면(결정 8) 파생하지 않는다
    xa_aug = _call(spans, "get_generation", facility_ids=["XA-PV01"], **AUG)
    xa_cut = _call(spans, "get_generation", facility_ids=["XA-PV01"], start_date="2026-08-01", end_date="2026-09-30")
    assert not member_mismatch(xa_aug, xa_cut) and not pair_derivable(xa_aug, xa_cut, spans)
    weather = [_call(spans, "get_weather", metric="일사량", aggregation="sum", **p) for p in (AUG, AUG)]
    assert not pair_derivable(*weather, spans)
