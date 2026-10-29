"""`Usage.used_facilities`(최종 수치에 실제 기여한 설비)와 `availability`(지표별 제공 기간) — D07 판정 재료 (합성 + 실제 데이터).

기록된 0은 기여, 결측으로 뺀 행의 설비는 기여 아님. None = 미기재, () = 실제 사용 없음.
"""

from __future__ import annotations

from datetime import date

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import metrics as m
from watt_data.query import registry
from watt_data.query.availability import metric_span
from watt_data.query.common import ToolResult, Usage
from watt_data.query.selection import Period

IRR = "일사합_MJm2"
SMP_COL = "SMP_주간평균_07to18"
DAY1, DAY2 = "2024-05-01", "2024-05-02"
PERIOD = {"start_date": DAY1, "end_date": DAY2}


def _call(frames, name, **args):
    result = registry.call(name, args, frames)
    assert isinstance(result, ToolResult), result
    return result


def _util_blank_row(facility_id, day):
    """이용률만 빈 01 행(발전량은 있음)."""
    return f"{facility_id},이름,본부,지상형,{day},100,5,,N,5,"


@pytest.fixture
def frames(make_frames, gen_row, weather_row, smp_row):
    generation = [
        gen_row("XA-PV01", DAY1, "5"),
        gen_row("XA-PV01", DAY2, "6"),
        gen_row("XA-PV02", DAY1, ""),  # 발전량 빈 행만 있음 → 결측
        gen_row("XB-PV01", DAY2, "0"),  # 기록된 0 → 기여
    ]
    weather = [weather_row(DAY1, {IRR: "10"}), weather_row(DAY2, {IRR: ""})]
    smp = [smp_row(DAY1, {SMP_COL: "100"})]  # DAY2 SMP 없음
    return make_frames(generation, smp, weather)


def test_generation_counts_recorded_zero_but_not_blank(frames):
    usage = _call(frames, "get_generation", **PERIOD).usage
    assert usage.facilities == ("XA-PV01", "XA-PV02", "XB-PV01")  # 고른 설비
    assert usage.used_facilities == ("XA-PV01", "XB-PV01")  # 실제 기여


def test_settlement_needs_both_generation_and_smp(frames):
    # DAY2에만 행이 있는 XB-PV01은 그날 SMP가 없어 정산에 기여하지 않는다
    assert _call(frames, "get_settlement", **PERIOD).usage.used_facilities == ("XA-PV01",)


def test_utilization_blank_rows_do_not_contribute(make_frames, gen_row):
    built = make_frames([gen_row("XA-PV01", DAY1, "5"), _util_blank_row("XB-PV01", DAY1)])
    usage = _call(built, "get_capacity_factor", metric="이용률", **PERIOD).usage
    assert usage.used_facilities == ("XA-PV01",)


def test_efficiency_uses_days_with_irradiance(make_frames, gen_row, weather_row):
    # 일사가 있는 날은 DAY1뿐: 그날 발전량 값이 있는 XA-PV01만 기여(XB-PV01은 DAY2에만 행)
    generation = [gen_row("XA-PV01", DAY1, "5"), gen_row("XA-PV01", DAY2, "6"), gen_row("XB-PV01", DAY2, "7")]
    built = make_frames(generation, weather_rows=[weather_row(DAY1, {IRR: "10"}), weather_row(DAY2, {IRR: ""})])
    result = _call(built, "get_capacity_factor", metric="kwh_per_mj", **PERIOD)
    assert result.values and result.usage.used_facilities == ("XA-PV01",)


def test_efficiency_without_value_has_no_contributor(make_frames, gen_row, weather_row):
    built = make_frames([gen_row("XA-PV01", DAY1, "5")], weather_rows=[weather_row(DAY1, {IRR: ""})])
    result = _call(built, "get_capacity_factor", metric="kwh_per_mj", **PERIOD)
    assert result.values == () and result.usage.used_facilities == ()


def test_date_series_tools_and_refuse_use_no_facility(frames):
    assert _call(frames, "get_weather", metric="일사량", aggregation="sum", **PERIOD).usage.used_facilities == ()
    assert _call(frames, "get_smp", kind="주간평균", **PERIOD).usage.used_facilities == ()
    assert _call(frames, "refuse", reason="item_not_in_data").usage.used_facilities == ()


def test_list_facilities_presents_every_listed_facility(frames):
    assert _call(frames, "list_facilities").usage.used_facilities == ("XA-PV01", "XA-PV02", "XB-PV01")


def test_unset_and_empty_are_different_in_dict():
    unset = Usage((), None, None, ())
    assert unset.used_facilities is None and unset.to_dict()["used_facilities"] is None
    assert Usage((), None, None, (), used_facilities=()).to_dict()["used_facilities"] == []


def test_metric_span_of_derived_metrics_is_intersection(frames):
    window = Period(date(2024, 5, 1), date(2024, 5, 2))
    assert metric_span(frames, m.METRICS["추정정산액"], window) == (date(2024, 5, 1), date(2024, 5, 1))
    assert metric_span(frames, m.METRICS["kwh_per_mj"], window) == (date(2024, 5, 1), date(2024, 5, 1))
    assert metric_span(frames, m.METRICS["강수량"], window) is None  # 값 없음
    # 적설(sparse)은 빈 날도 기상 행이 있으면 제공 기간
    assert metric_span(frames, m.METRICS["적설"], window) == (date(2024, 5, 1), date(2024, 5, 2))


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_real_group_query_before_short_history_start_does_not_use_them():
    """그룹 질의에서 데이터 시작 전인 BR-PV06·07은 고른 설비에는 있어도 실제 기여 설비에는 없다."""
    from watt_data.query.frames import load_frames

    frames = load_frames()
    early = _call(frames, "get_generation", start_date="2024-06-15", end_date="2024-06-15")
    assert {"BR-PV06", "BR-PV07"} <= set(early.usage.facilities)
    assert not {"BR-PV06", "BR-PV07"} & set(early.usage.used_facilities)
    late = _call(frames, "get_generation", start_date="2026-05-01", end_date="2026-05-31")
    assert {"BR-PV06", "BR-PV07"} <= set(late.usage.used_facilities)
