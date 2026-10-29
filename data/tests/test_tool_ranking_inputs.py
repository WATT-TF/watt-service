"""tools/ranking.py `get_daily_ranking`: 기상·SMP·적설, 효율, 돌려준 날 기준 usage, 지원 범위 (합성 입력).

합성 데이터만 쓴다(공개 질문 원문·ID·정답값 없음).
"""

from __future__ import annotations

import pytest

from watt_data.query import registry
from watt_data.query.common import ToolResult
from watt_data.query.judgement import CallRecord, judge

IRR, TEMP, SNOW = "일사합_MJm2", "평균기온_C", "적설최대_cm"
SMP_COL = "SMP_주간평균_07to18"
BOTH = ["XA-PV01", "XB-PV01"]


def _call(frames, **args):
    args = {"start_date": "2024-07-01", "end_date": "2024-07-05", **args}
    result = registry.call("get_daily_ranking", args, frames)
    assert isinstance(result, ToolResult), result
    return result


def _ranked(result):
    return [(v.label, v.value, v.rank) for v in result.values]


def _excluded(result):
    return [(e.reason, e.days) for e in result.usage.excluded_days]


def _row(facility_id, day, kwh, capacity="100", flag="N"):
    return f"{facility_id},이름,본부,지상형,{day},{capacity},{kwh},0.1,{flag},{kwh},"


# ── 기상·SMP ─────────────────────────────────────────────────────────────


def test_weather_ranking_reads_one_value_per_day_and_ignores_facilities(make_frames, weather_row):
    weather = [
        weather_row(f"2024-07-0{day}", {TEMP: value})
        for day, value in (("1", "20"), ("2", "25"), ("3", ""), ("5", "25"))
    ]
    result = _call(make_frames([], weather_rows=weather), metric="평균기온", facility_ids=["XB-PV01"], n=3)
    assert _ranked(result) == [("2024-07-02", 25.0, 1), ("2024-07-05", 25.0, 2), ("2024-07-01", 20.0, 3)]
    assert _excluded(result) == [("metric_missing", 1), ("no_row", 1)]  # 07-03은 빈 값, 07-04는 행 없음
    usage = result.usage
    assert (usage.facilities, usage.used_facilities, result.members) == ((), (), None)
    assert (usage.weather_requested, usage.irradiance_requested) == (True, False)
    assert result.coverage == "partial" and result.values[0].unit == "°C"


def test_irradiance_ranking_marks_irradiance_requested(make_frames, weather_row):
    weather = [weather_row("2024-07-01", {IRR: "12"}), weather_row("2024-07-02", {IRR: "0"})]
    result = _call(make_frames([], weather_rows=weather), metric="일사량", end_date="2024-07-02", order="bottom", n=1)
    assert _ranked(result) == [("2024-07-02", 0.0, 1)]  # 기록된 0은 값이다
    assert result.usage.irradiance_requested and result.coverage == "full"


def test_snow_blank_days_are_no_record_not_exclusions(make_frames, weather_row):
    weather = [
        weather_row(f"2024-07-0{day}", {SNOW: value})
        for day, value in (("1", "2"), ("2", ""), ("3", "5"), ("4", ""), ("5", ""))
    ]
    result = _call(make_frames([], weather_rows=weather), metric="적설")
    assert _ranked(result) == [("2024-07-03", 5.0, 1), ("2024-07-01", 2.0, 2)]
    assert _excluded(result) == [] and result.coverage == "full"
    assert any("기록 없음" in n for n in result.notes)
    empty = _call(
        make_frames([], weather_rows=[weather_row("2024-07-01", {TEMP: "20"})]), metric="적설", end_date="2024-07-01"
    )
    assert empty.values == () and empty.coverage == "none" and any("기록이 없다" in n for n in empty.notes)


def test_smp_ranking_uses_the_weekly_average_column(make_frames, smp_row):
    smp = [smp_row(f"2024-07-0{day}", {SMP_COL: value}) for day, value in (("1", "100"), ("2", "90"), ("3", "120"))]
    result = _call(make_frames([], smp), metric="SMP", end_date="2024-07-03", order="bottom", n=2)
    assert _ranked(result) == [("2024-07-02", 90.0, 1), ("2024-07-01", 100.0, 2)]
    assert result.values[0].unit == "원/kWh" and SMP_COL in result.values[0].formula
    assert (result.usage.weather_requested, result.usage.irradiance_requested) == (False, False)


# ── 효율 ─────────────────────────────────────────────────────────────────


@pytest.fixture
def efficiency_frames(make_frames, weather_row):
    """07-01: 합 30 ÷ 일사 10 · 07-02: 30 ÷ 5 · 07-03 일사 0 · 07-04 일사 없음 · 07-05 XB-PV01 발전량 빔."""
    gen = {"1": ("10", "20"), "2": ("12", "18"), "3": ("1", "1"), "4": ("1", "1"), "5": ("4", "")}
    rows = [_row("XA-PV01", f"2024-07-0{d}", xa) for d, (xa, _) in gen.items()]
    rows += [_row("XB-PV01", f"2024-07-0{d}", xb, capacity="300") for d, (_, xb) in gen.items()]
    irradiance = {"1": "10", "2": "5", "3": "0", "4": "", "5": "2"}
    return make_frames(rows, weather_rows=[weather_row(f"2024-07-0{d}", {IRR: v}) for d, v in irradiance.items()])


def test_efficiency_is_the_daily_ratio_over_the_selected_facilities(efficiency_frames):
    result = _call(efficiency_frames, metric="kwh_per_mj", facility_ids=BOTH)
    assert _ranked(result) == [("2024-07-02", pytest.approx(6.0), 1), ("2024-07-01", pytest.approx(3.0), 2)]
    assert _excluded(result) == [("generation_missing", 1), ("irradiance_missing", 1), ("irradiance_zero", 1)]
    usage = result.usage
    assert (usage.weather_requested, usage.irradiance_requested, result.coverage) == (True, True, "partial")
    assert usage.used_facilities == ("XA-PV01", "XB-PV01") and result.values[0].unit == "kWh/MJ"
    assert [e.source_file[:2] for e in result.evidence] == ["01", "02"]


def test_per_capacity_efficiency_divides_by_that_days_capacity_times_irradiance(efficiency_frames):
    result = _call(efficiency_frames, metric="kwh_per_kw_mj", facility_ids=BOTH, order="bottom")
    # 07-01 30 ÷ ((100+300)×10), 07-02 30 ÷ ((100+300)×5)
    assert _ranked(result) == [("2024-07-01", pytest.approx(0.0075), 1), ("2024-07-02", pytest.approx(0.015), 2)]
    assert result.values[0].unit == "kWh/kW/MJ" and "설비용량_kW" in result.evidence[0].columns


def test_zero_capacity_day_has_no_denominator_and_does_not_crash(make_frames, weather_row):
    frames = make_frames(
        [_row("XA-PV01", "2024-07-01", "10", capacity="0")], weather_rows=[weather_row("2024-07-01", {IRR: "10"})]
    )
    result = _call(frames, metric="kwh_per_kw_mj", facility_ids=["XA-PV01"], end_date="2024-07-01")
    assert result.values == () and result.coverage == "none" and _excluded(result) == [("capacity_missing", 1)]


@pytest.mark.parametrize("metric", ["kwh_per_mj", "kwh_per_kw_mj"])
@pytest.mark.parametrize("blank", ["", "NaN"])
def test_efficiency_blank_generation_counts_as_missing_and_gets_the_caveat(make_frames, weather_row, metric, blank):
    # 행은 있지만 발전량이 빈 날: 순위에서 빼고(generation_missing) 결측 설비-일로도 센다 → ZERO_OR_MISSING_DAYS
    rows = [_row("XA-PV01", "2024-07-01", "10"), _row("XA-PV01", "2024-07-02", blank)]
    weather = [weather_row(day, {IRR: "10"}) for day in ("2024-07-01", "2024-07-02")]
    frames = make_frames(rows, weather_rows=weather)
    args = {"metric": metric, "start_date": "2024-07-01", "end_date": "2024-07-02", "facility_ids": ["XA-PV01"]}
    result = registry.call("get_daily_ranking", args, frames)
    assert _excluded(result) == [("generation_missing", 1)] and result.usage.missing_days == 1
    judged = judge([CallRecord("get_daily_ranking", args, result)], frames)
    assert "ZERO_OR_MISSING_DAYS" in judged.caveats


# ── 돌려준 날 기준 usage ──────────────────────────────────────────────────


def test_unit_correction_follows_the_rows_behind_the_returned_days(make_frames):
    frames = make_frames([_row("XA-PV01", "2024-07-01", "5", flag="Y(÷1000)"), _row("XA-PV01", "2024-07-02", "9")])
    top = _call(frames, metric="발전량", facility_ids=["XA-PV01"], end_date="2024-07-02", n=1)
    bottom = _call(frames, metric="발전량", facility_ids=["XA-PV01"], end_date="2024-07-02", n=1, order="bottom")
    assert (top.values[0].label, top.usage.unit_corrected_rows) == (
        "2024-07-02",
        0,
    )  # 보정 행은 순위에서 밀려 답에 안 나감
    assert (bottom.values[0].label, bottom.usage.unit_corrected_rows) == ("2024-07-01", 1)
    assert any("단위 보정" in note for note in bottom.notes)


def test_used_facilities_are_the_ones_behind_the_returned_days(make_frames, gen_row):
    # XB-PV01은 07-01에만 데이터가 있다(데이터 기간 하루)
    rows = [
        gen_row("XA-PV01", "2024-07-01", "5"),
        gen_row("XA-PV01", "2024-07-02", "9"),
        gen_row("XB-PV01", "2024-07-01", "1"),
    ]
    frames = make_frames(rows)
    one = _call(frames, metric="발전량", facility_ids=BOTH, end_date="2024-07-02", n=1)
    two = _call(frames, metric="발전량", facility_ids=BOTH, end_date="2024-07-02", n=2)
    assert (one.values[0].label, one.usage.used_facilities) == ("2024-07-02", ("XA-PV01",))
    assert two.usage.used_facilities == ("XA-PV01", "XB-PV01")


# ── 지원 범위 ────────────────────────────────────────────────────────────


def test_period_outside_support_returns_none_without_crash(make_frames, gen_row):
    frames = make_frames([gen_row("XA-PV01", "2024-07-01", "5")])
    for metric in ("발전량", "kwh_per_mj", "평균기온"):
        result = _call(frames, metric=metric, start_date="2020-01-01", end_date="2020-02-01")
        assert result.values == () and result.coverage == "none"


def test_period_clipped_to_the_support_range_is_partial(make_frames, gen_row):
    frames = make_frames([gen_row("XA-PV01", "2023-11-01", "5"), gen_row("XA-PV01", "2023-11-02", "3")])
    result = _call(frames, metric="발전량", facility_ids=["XA-PV01"], start_date="2023-10-30", end_date="2023-11-02")
    assert [label for label, *_ in _ranked(result)] == ["2023-11-01", "2023-11-02"]
    assert result.usage.clipped and result.coverage == "partial"
