"""하루 값의 설비 누락일·빈 값 처리(조건부 근거 합의 v0.5 2-1절 합성 a~g)와 근거 filter의 지명 설비.

합성 데이터만 쓴다(공개 질문 원문·ID·정답값 없음). A = XA-PV01, B = XB-PV01이고 둘 다 7월이 데이터 기간 안이다.
"""

from __future__ import annotations

import pytest

from watt_data.query import registry
from watt_data.query.common import ToolResult

A, B = "XA-PV01", "XB-PV01"
TEMP = "평균기온_C"
ALWAYS = {"condition_metric": "평균기온", "operator": ">=", "threshold": -100}
# 날짜 → (A 발전량, B 발전량). None = 행 없음, "" = 행은 있고 값이 빔
DAYS = {
    "2024-07-01": ("10", None),  # a: B 행 없음
    "2024-07-02": ("10", ""),  # b: B 값 빔
    "2024-07-03": ("10", "0"),  # c: B 영
    "2024-07-05": (None, None),  # e: 둘 다 행 없음
    "2024-07-06": ("", ""),  # f: 둘 다 값 빔
}


@pytest.fixture
def frames(make_frames, gen_row, weather_row):
    gen = [gen_row(f, day, "1") for f in (A, B) for day in ("2023-11-01", "2026-08-31")]
    for day, values in DAYS.items():
        gen += [gen_row(f, day, kwh) for f, kwh in zip((A, B), values, strict=True) if kwh is not None]
    gen += [gen_row(A, "2024-07-04", "10"), gen_row("XA-PV02", "2024-07-10", "1")]  # d: XA-PV02는 07-10부터
    weather = [weather_row(f"2024-07-{d:02d}", {TEMP: "25"}) for d in range(1, 11)]
    return make_frames(gen, weather_rows=weather)


def _call(frames, tool, day, facility_ids=(A, B), **args):
    full = {"start_date": day, "end_date": day, "facility_ids": list(facility_ids), **args}
    result = registry.call(tool, full, frames)
    assert isinstance(result, ToolResult), result
    return result


def _rank(frames, day, facility_ids=(A, B)):
    return _call(frames, "get_daily_ranking", day, facility_ids, metric="발전량")


@pytest.mark.parametrize(
    ("day", "value", "missing_facilities", "missing_days", "zero_days"),
    [
        ("2024-07-01", 10.0, (B,), 1, 0),  # a
        ("2024-07-02", 10.0, (), 1, 0),  # b: 빈 값은 합계에 0, 행은 있다
        ("2024-07-03", 10.0, (), 0, 1),  # c: 영은 값이다
        ("2024-07-06", 0.0, (), 2, 0),  # f: 행이 모두 있고 값이 모두 빔 → 0인 후보
    ],
)
def test_day_value_rules(frames, day, value, missing_facilities, missing_days, zero_days):
    result = _rank(frames, day)
    assert [(v.label, v.value, v.missing_facilities) for v in result.values] == [(day, value, missing_facilities)]
    assert (result.usage.missing_days, result.usage.zero_days, result.usage.excluded_days) == (
        missing_days,
        zero_days,
        (),
    )


def test_facility_outside_its_data_period_is_not_a_missing_facility(frames):
    # d: XA-PV02는 07-10부터 데이터가 있어 07-04에는 기대 설비가 아니다
    result = _rank(frames, "2024-07-04", (A, "XA-PV02"))
    assert [(v.value, v.missing_facilities) for v in result.values] == [(10.0, ())]
    assert result.usage.missing_days == 0


def test_day_without_any_row_is_not_a_candidate(frames):
    # e: 두 설비 모두 행이 없으면 0으로 채우지 않고 뺀다(행이 없는 날은 보간하지 않는다)
    result = _rank(frames, "2024-07-05")
    assert result.values == () and result.usage.missing_days == 2
    assert [(e.reason, e.days) for e in result.usage.excluded_days] == [("generation_missing", 1)]


def test_same_day_value_across_ranking_extremes_sum_and_mean(frames):
    # g: (a)의 하루 값은 어디서나 같고, 설비 누락은 하루를 고르는 행(순위·max·min)에만 붙는다
    rows = {"rank": _rank(frames, "2024-07-01").values[0]}
    for how in ("max", "min", "sum", "mean"):
        result = _call(
            frames, "get_conditional_summary", "2024-07-01", target_metric="발전량", aggregation=how, **ALWAYS
        )
        rows[how] = result.values[0]
        assert result.usage.missing_days == 1
    assert {how: row.value for how, row in rows.items()} == dict.fromkeys(rows, 10.0)
    assert {how: row.missing_facilities for how, row in rows.items()} == {
        "rank": (B,),
        "max": (B,),
        "min": (B,),
        "sum": (),
        "mean": (),
    }


def test_settlement_day_uses_present_rows(frames, make_frames, gen_row, smp_row):
    gen = [gen_row(f, day, "1") for f in (A, B) for day in ("2023-11-01", "2026-08-31")]
    gen += [gen_row(A, "2024-07-01", "10")]
    priced = make_frames(gen, [smp_row("2024-07-01", {"SMP_주간평균_07to18": "100"})])
    result = _call(priced, "get_daily_ranking", "2024-07-01", metric="추정정산액")
    assert [(v.value, v.missing_facilities, v.evidence) for v in result.values] == [(1000.0, (B,), 0)]
    assert result.evidence[0].source_file.startswith("01")  # 값은 01 근거 줄을 가리킨다(설비 조건이 있는 줄)


# ── 근거 filter: 직접 지명한 설비는 데이터가 없어도 남긴다 ─────────────────


@pytest.mark.parametrize(
    ("tool", "extra"),
    [
        ("get_generation", {}),
        ("get_settlement", {}),
        ("get_capacity_factor", {"metric": "이용률"}),
        ("get_monthly_series", {"metric": "발전량"}),
        ("get_daily_ranking", {"metric": "발전량"}),
        ("get_conditional_summary", {"target_metric": "발전량", "aggregation": "sum", **ALWAYS}),
    ],
)
def test_named_facility_without_data_stays_in_the_filter_with_zero_rows(frames, tool, extra):
    named = _call(frames, tool, "2024-07-04", ("XA-PV02",), **extra)
    assert named.evidence[0].filter.startswith("설비ID in [XA-PV02] and ") and named.evidence[0].row_count == 0
    # 그룹(본부)으로 들어와 빠진 설비는 적지 않는다(그룹 합계 근거는 계산에 쓴 설비만)
    group = _call(frames, tool, "2024-07-04", ("가본부",), **extra)
    assert group.evidence[0].filter.startswith("설비ID in [XA-PV01] and ")
    # 그룹과 직접 지명이 섞이면 지명 설비만 남긴다(마스터 순서)
    mixed = _call(frames, tool, "2024-07-04", ("XB-PV01", "가본부", "XA-PV02"), **extra)
    assert mixed.evidence[0].filter.startswith("설비ID in [XA-PV01, XA-PV02, XB-PV01] and ")
    assert mixed.evidence[0].row_count == group.evidence[0].row_count  # 07-04에는 XA-PV01 행만 있다
