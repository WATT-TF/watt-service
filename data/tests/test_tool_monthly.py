"""tools/monthly.py `get_monthly_series`: 월 경계·개수 미절단·집계 규칙·빈 월·극값·판정기 계약 (합성 + 실제 데이터).

합성 데이터만 쓴다(공개 질문 원문·ID·정답값 없음).
"""

from __future__ import annotations

import re
from datetime import date

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import metrics as m
from watt_data.query import registry
from watt_data.query.common import ToolError, ToolResult
from watt_data.query.compare import representative
from watt_data.query.judgement import CallRecord, judge
from watt_data.query.tools.monthly import LABEL_HIGH, LABEL_LOW, PERIOD_LABELS, default_aggregation

MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
SMP_COL, RAIN, TEMP, SNOW = "SMP_주간평균_07to18", "강수량_mm", "평균기온_C", "적설최대_cm"


def _call(frames, **args):
    result = registry.call("get_monthly_series", args, frames)
    assert isinstance(result, ToolResult), result
    return result


def _months(result):
    return [
        (v.label, v.value, str(v.period_start), str(v.period_end), v.observed_days)
        for v in result.values
        if MONTH.match(v.label)
    ]


def _extremes(result):
    return {v.label: (v.value, str(v.period_start)) for v in result.values if v.label in (LABEL_HIGH, LABEL_LOW)}


def _period(result):
    return [v for v in result.values if v.label in PERIOD_LABELS.values()]


def _util_row(facility_id, day, util, kwh="5"):
    return f"{facility_id},이름,본부,지상형,{day},100,{kwh},{util},N,{kwh},"


def test_month_boundaries_leap_year_and_partial_months(make_frames, gen_row):
    rows = [
        gen_row("XA-PV01", d, v)
        for d, v in (("2024-01-31", "5"), ("2024-02-01", "3"), ("2024-02-29", "2"), ("2024-03-01", "4"))
    ]
    result = _call(make_frames(rows), metric="발전량", start_date="2024-01-15", end_date="2024-03-10")
    assert _months(result) == [
        ("2024-01", 5.0, "2024-01-15", "2024-01-31", 1),  # 요청 시작이 월 중간이면 그날부터
        ("2024-02", 5.0, "2024-02-01", "2024-02-29", 2),  # 윤년 말일
        ("2024-03", 4.0, "2024-03-01", "2024-03-10", 1),  # 요청 끝이 월 중간이면 그날까지
    ]


def test_more_than_twelve_months_are_not_truncated(make_frames, gen_row):
    days = [
        f"{y}-{mm:02d}-01"
        for y, mm in [(2023, 11), (2023, 12)] + [(2024, i) for i in range(1, 13)] + [(2025, 1), (2025, 2)]
    ]
    result = _call(
        make_frames([gen_row("XA-PV01", d, "1") for d in days]),
        metric="발전량",
        start_date="2023-11",
        end_date="2025-02",
    )
    assert len(_months(result)) == 16 and len(result.values) == 19  # 월 16 + 최고·최저 + 기간 합계


def test_generation_sums_all_facilities(make_frames, gen_row):
    rows = [
        gen_row("XA-PV01", "2024-05-01", "5"),
        gen_row("XB-PV01", "2024-05-01", "7"),
        gen_row("XB-PV01", "2024-05-02", "1"),
    ]
    result = _call(make_frames(rows), metric="발전량", start_date="2024-05-01", end_date="2024-05-02")
    # 같은 날 여러 설비 값을 모두 더한다(날짜로 묶어 덮어쓰지 않음). observed_days는 설비-일이 아니라 날 수
    assert _months(result)[0][1] == 13.0 and _months(result)[0][4] == 2
    assert result.usage.used_facilities == ("XA-PV01", "XB-PV01")


def test_utilization_is_row_mean_not_mean_of_daily_means(make_frames):
    rows = [
        _util_row("XA-PV01", "2024-05-01", "0.1"),
        _util_row("XB-PV01", "2024-05-01", "0.3"),
        _util_row("XA-PV01", "2024-05-02", "0.5"),
    ]
    value = _months(_call(make_frames(rows), metric="이용률", start_date="2024-05-01", end_date="2024-05-02"))[0][1]
    assert value == pytest.approx(30.0)  # 행 평균 (0.1+0.3+0.5)/3×100. 날짜 평균의 평균이면 35


def test_settlement_is_daily_product_summed_and_skips_missing_smp(make_frames, gen_row, smp_row):
    rows = [
        gen_row("XA-PV01", "2024-05-01", "10"),
        gen_row("XA-PV01", "2024-05-02", "20"),
        gen_row("XA-PV01", "2024-05-03", "5"),
    ]
    smp = [smp_row("2024-05-01", {SMP_COL: "100"}), smp_row("2024-05-02", {SMP_COL: "200"})]  # 05-03 SMP 없음
    result = _call(make_frames(rows, smp), metric="추정정산액", start_date="2024-05-01", end_date="2024-05-03")
    assert _months(result)[0][1] == 5000.0  # 10×100 + 20×200. 월 합계끼리 곱하면 30×150 = 4500
    assert [(e.reason, e.days) for e in result.usage.excluded_days] == [("smp_missing", 1)]
    assert result.coverage == "partial" and len(result.evidence) == 2


def test_zero_month_is_kept_and_empty_month_is_omitted(make_frames, gen_row):
    rows = [gen_row("XA-PV01", "2024-01-10", "0"), gen_row("XA-PV01", "2024-03-10", "5")]  # 2월 행 없음
    result = _call(make_frames(rows), metric="발전량", start_date="2024-01", end_date="2024-03")
    assert [label for label, *_ in _months(result)] == ["2024-01", "2024-03"]
    assert _extremes(result) == {LABEL_HIGH: (5.0, "2024-03-01"), LABEL_LOW: (0.0, "2024-01-01")}


def test_no_values_is_none(make_frames, gen_row):
    result = _call(
        make_frames([gen_row("XA-PV01", "2024-01-10", "")]), metric="발전량", start_date="2024-01", end_date="2024-01"
    )
    assert result.values == () and result.coverage == "none" and result.usage.used_facilities == ()


def test_extreme_ties_pick_earliest_month_with_note(make_frames, gen_row):
    rows = [gen_row("XA-PV01", d, v) for d, v in (("2024-01-05", "5"), ("2024-02-05", "5"), ("2024-03-05", "3"))]
    result = _call(make_frames(rows), metric="발전량", start_date="2024-01", end_date="2024-03")
    assert _extremes(result)[LABEL_HIGH] == (5.0, "2024-01-01")
    assert any("가장 이른 달" in n for n in result.notes)
    assert not any(ch.isdigit() for n in result.notes for ch in n)


def test_facility_metric_aggregation_is_fixed(make_frames, gen_row):
    frames = make_frames([gen_row("XA-PV01", "2024-01-05", "5")])
    period = {"start_date": "2024-01", "end_date": "2024-01"}
    error = registry.call("get_monthly_series", {"metric": "발전량", "aggregation": "max", **period}, frames)
    assert isinstance(error, ToolError) and error.code == "bad_arguments" and error.valid == ("sum",)
    assert isinstance(
        registry.call("get_monthly_series", {"metric": "발전량", "aggregation": "sum", **period}, frames), ToolResult
    )
    utilization = registry.call("get_monthly_series", {"metric": "이용률", "aggregation": "sum", **period}, frames)
    assert isinstance(utilization, ToolError) and utilization.valid == ("mean",)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("일사량", "sum"),
        ("일조시간", "sum"),
        ("강수량", "sum"),
        ("평균기온", "mean"),
        ("평균습도", "mean"),
        ("적설", "max"),
        ("SMP", "mean"),
    ],
)
def test_default_aggregation_by_metric(name, expected):
    assert default_aggregation(m.METRICS[name]) == expected


def test_weather_one_value_per_date_default_and_explicit(make_frames, weather_row):
    rows = [weather_row("2024-06-01", {RAIN: "3", TEMP: "20"})] * 2 + [
        weather_row("2024-06-02", {RAIN: "5", TEMP: "24"})
    ]
    frames = make_frames([], weather_rows=rows)
    period = {"start_date": "2024-06-01", "end_date": "2024-06-02"}
    assert _months(_call(frames, metric="강수량", **period))[0][1] == 8.0  # 날짜당 한 값의 합(기본 sum)
    assert _months(_call(frames, metric="평균기온", **period))[0][1] == 22.0  # 기본 mean
    assert _months(_call(frames, metric="평균기온", aggregation="max", **period))[0][1] == 24.0  # 명시하면 그대로
    usage = _call(frames, metric="평균기온", **period).usage
    assert usage.weather_requested and usage.used_facilities == () and usage.facilities == ()


def test_snow_months_without_record_have_no_row_and_a_note(make_frames, weather_row):
    rows = [
        weather_row("2024-01-10", {SNOW: "4"}),
        weather_row("2024-02-10", {SNOW: ""}),
        weather_row("2024-03-10", {SNOW: ""}),
    ]
    result = _call(make_frames([], weather_rows=rows), metric="적설", start_date="2024-01", end_date="2024-03")
    assert [label for label, *_ in _months(result)] == ["2024-01"]
    assert any("기록이 없는 달" in n for n in result.notes)


def test_short_history_member_and_evidence(make_frames, gen_row):
    rows = [gen_row("XA-PV01", "2024-05-01", "5"), gen_row("XA-PV02", "2026-04-01", "3")]
    result = _call(
        make_frames(rows), metric="발전량", start_date="2024-05", end_date="2024-05", facility_ids=["가본부"]
    )
    assert [e.facility_id for e in result.members.excluded] == ["XA-PV02"]
    assert result.usage.used_facilities == ("XA-PV01",)
    assert result.evidence[0].columns == ("설비ID", "일자", "발전량_kWh", "단위보정")


def test_nan_generation_is_missing_not_a_crash(make_frames, gen_row):
    rows = [
        gen_row("XA-PV01", "2024-01-10", "NaN"),
        gen_row("XA-PV01", "2024-02-10", "5"),
        gen_row("XA-PV01", "2024-03-10", "nan"),
    ]
    result = _call(
        make_frames(rows), metric="발전량", start_date="2024-01", end_date="2024-03", facility_ids=["XA-PV01"]
    )
    assert [label for label, *_ in _months(result)] == ["2024-02"]  # NaN 월은 값 없는 월
    assert _extremes(result)[LABEL_HIGH] == (5.0, "2024-02-01")
    assert result.usage.missing_days >= 2  # NaN 행은 결측으로 센다


def test_nan_utilization_is_excluded_from_row_mean(make_frames):
    rows = [_util_row("XA-PV01", "2024-05-01", "0.2"), _util_row("XA-PV01", "2024-05-02", "NaN")]
    result = _call(make_frames(rows), metric="이용률", start_date="2024-05-01", end_date="2024-05-02")
    assert _months(result)[0][1] == pytest.approx(20.0)
    assert [(e.reason, e.days) for e in result.usage.excluded_days] == [("metric_missing", 1)]


def test_nan_smp_day_is_excluded_from_settlement(make_frames, gen_row, smp_row):
    rows = [gen_row("XA-PV01", "2024-05-01", "10"), gen_row("XA-PV01", "2024-05-02", "20")]
    smp = [smp_row("2024-05-01", {SMP_COL: "100"}), smp_row("2024-05-02", {SMP_COL: "NaN"})]
    result = _call(make_frames(rows, smp), metric="추정정산액", start_date="2024-05-01", end_date="2024-05-02")
    assert _months(result)[0][1] == 1000.0
    assert [(e.reason, e.days) for e in result.usage.excluded_days] == [("smp_missing", 1)]


def test_weather_month_tie_note_says_month_not_day(make_frames, weather_row):
    # 일별 값은 모두 다르지만 두 달의 합계가 같다 → "가장 이른 달" 문구, "날짜" 문구는 없음
    rows = [
        weather_row(d, {RAIN: v})
        for d, v in (("2024-01-05", "1"), ("2024-01-06", "4"), ("2024-02-05", "2"), ("2024-02-06", "3"))
    ]
    result = _call(make_frames([], weather_rows=rows), metric="강수량", start_date="2024-01", end_date="2024-02")
    assert _extremes(result)[LABEL_HIGH] == (5.0, "2024-01-01")
    assert any("가장 이른 달" in n for n in result.notes) and not any("가장 이른 날짜" in n for n in result.notes)


# --- 판정기(D07 계약) 연결: 월 라벨 형식으로 빈 월을 찾는다 ---


def _judge_monthly(frames, purpose=None, **args):
    result = registry.call("get_monthly_series", args, frames)
    return judge((CallRecord("get_monthly_series", args, result, purpose=purpose),), frames)


def test_judge_missing_month_depends_on_purpose(make_frames, gen_row):
    # XA-PV01 데이터 기간 안에서 2024-02 행이 통째로 없다
    rows = [
        gen_row("XA-PV01", "2023-11-01", "1"),
        gen_row("XA-PV01", "2024-01-10", "5"),
        gen_row("XA-PV01", "2024-03-10", "4"),
        gen_row("XA-PV01", "2026-08-31", "1"),
    ]
    frames = make_frames(rows)
    args = {"metric": "발전량", "start_date": "2024-01-10", "end_date": "2024-03-10", "facility_ids": ["XA-PV01"]}
    series = _judge_monthly(frames, **args)
    assert series.status == "partial" and series.calls[0].reasons == ("missing_months",)
    assert _judge_monthly(frames, purpose="extrema_only", **args).status == "answered"


def test_judge_weather_months_after_data_end(make_frames, weather_row):
    rows = [weather_row("2023-11-01", {TEMP: "10"}), weather_row("2025-12-15", {TEMP: "2"})]
    result = _judge_monthly(
        make_frames([], weather_rows=rows), metric="평균기온", start_date="2025-12", end_date="2026-01"
    )
    assert (result.status, result.caveats) == ("partial", ("NO_WEATHER_2026",))


def test_judge_snow_months_without_record_are_answered(make_frames, weather_row):
    rows = [
        weather_row("2023-11-01", {SNOW: ""}),
        weather_row("2024-01-10", {SNOW: "4"}),
        weather_row("2024-02-10", {SNOW: ""}),
        weather_row("2025-12-31", {SNOW: ""}),
    ]
    result = _judge_monthly(make_frames([], weather_rows=rows), metric="적설", start_date="2024-01", end_date="2024-02")
    assert (result.status, result.caveats) == ("answered", ())


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_matches_existing_monthly_function_and_period_tools():
    """기존 monthly_generation과 같은 월·값(회귀 무변), 월 정산액은 같은 달 get_settlement 합계와 같다."""
    from watt_data.query.calculations import monthly_generation
    from watt_data.query.frames import load_frames

    frames = load_frames()
    start, end, ids = "2024-01-01", "2025-12-31", ["SB-PV01", "BR-PV03"]
    old = monthly_generation(list(frames.generation), start, end, ids).value
    new = {
        label: value
        for label, value, *_ in _months(
            _call(frames, metric="발전량", start_date=start, end_date=end, facility_ids=ids)
        )
    }
    assert new.keys() == old.keys() and all(new[k] == pytest.approx(old[k], rel=1e-12) for k in old)
    month = _months(_call(frames, metric="추정정산액", start_date="2025-03", end_date="2025-03", facility_ids=ids))[0][
        1
    ]
    total = registry.call(
        "get_settlement", {"start_date": "2025-03", "end_date": "2025-03", "facility_ids": ids}, frames
    )
    assert month == pytest.approx(total.values[0].value, rel=1e-12)
    assert date(2025, 3, 1) == next(v.period_start for v in total.values)


def test_period_row_sums_all_rows_and_is_last(make_frames, gen_row):
    rows = [gen_row("XA-PV01", "2025-01-02", "10"), gen_row("XA-PV01", "2025-03-05", "4")]
    result = _call(make_frames(rows), metric="발전량", start_date="2025-01", end_date="2025-03")
    row = result.values[-1]
    assert (row.label, row.value, row.observed_days) == ("기간 합계", 14.0, 2)
    assert (str(row.period_start), str(row.period_end)) == ("2025-01-01", "2025-03-31")
    assert "by 월" not in row.formula


def test_period_mean_is_row_mean_not_mean_of_month_means(make_frames):
    rows = [_util_row("XA-PV01", "2025-01-01", "0.1"), _util_row("XA-PV01", "2025-01-02", "0.1")]
    rows += [_util_row("XA-PV01", "2025-02-01", "0.4")]
    result = _call(make_frames(rows), metric="이용률", start_date="2025-01", end_date="2025-02")
    assert _period(result)[0].label == "기간 평균"
    assert _period(result)[0].value == pytest.approx(20.0)  # 월 평균의 평균이면 25.0


def test_one_month_has_no_period_row(make_frames, gen_row):
    rows = [gen_row("XA-PV01", "2025-01-02", "10")]
    assert _period(_call(make_frames(rows), metric="발전량", start_date="2025-01", end_date="2025-03")) == []


def test_period_row_covers_the_requested_window_even_if_edge_months_are_empty(make_frames, gen_row):
    rows = [gen_row("XA-PV01", "2025-02-02", "10"), gen_row("XA-PV01", "2025-03-05", "4")]
    result = _call(make_frames(rows), metric="발전량", start_date="2025-01", end_date="2025-06")
    row = _period(result)[0]
    assert (str(row.period_start), str(row.period_end)) == ("2025-01-01", "2025-06-30")
    assert (str(result.usage.start), str(result.usage.end)) == ("2025-01-01", "2025-06-30")


def test_period_row_with_an_empty_month_is_still_partial(make_frames, gen_row):
    rows = [gen_row("XA-PV01", "2025-01-02", "10"), gen_row("XA-PV01", "2025-03-05", "4")]
    frames = make_frames(rows)
    args = {"metric": "발전량", "start_date": "2025-01", "end_date": "2025-03", "facility_ids": ["XA-PV01"]}
    result = _call(frames, **args)
    assert _period(result)[0].value == 14.0
    verdict = judge([CallRecord("get_monthly_series", args, result)], frames)
    assert verdict.status == "partial" and "missing_months" in verdict.calls[0].reasons


def test_period_row_follows_explicit_aggregation_and_is_not_representative(make_frames, weather_row):
    rows = [weather_row("2025-01-01", {TEMP: "2"}), weather_row("2025-02-01", {TEMP: "9"})]
    result = _call(
        make_frames([], weather_rows=rows),
        metric="평균기온",
        aggregation="max",
        start_date="2025-01",
        end_date="2025-02",
    )
    assert (_period(result)[0].label, _period(result)[0].value) == ("기간 최댓값", 9.0)
    assert representative(result) is None


@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
@pytest.mark.parametrize(
    ("metric", "tool", "label"),
    [("발전량", "get_generation", "기간 합계"), ("이용률", "get_capacity_factor", "기간 평균 이용률")],
)
def test_period_row_equals_period_tool(metric, tool, label):
    from watt_data.query.frames import load_frames

    frames = load_frames()
    args = {"start_date": "2024-01", "end_date": "2024-12", "facility_ids": ["BR-PV03", "SB-PV01"]}
    expected = next(v.value for v in registry.call(tool, args, frames).values if v.label == label)
    assert _period(_call(frames, metric=metric, **args))[0].value == pytest.approx(expected, rel=1e-12)
