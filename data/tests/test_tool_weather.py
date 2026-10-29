"""tools/weather.py `get_weather`: 날짜당 1행·결측 제외·집계·근거·ToolResult 계약 (합성 데이터 + 기존 함수·04 대조)."""

from __future__ import annotations

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import metrics, registry
from watt_data.query.common import ToolResult

RAIN = "강수량_mm"
TEMP = "평균기온_C"
IRR = "일사합_MJm2"
SUN = "일조합_hr"
# 06 v1.0에서 출력 지표가 된 풍속·전운량(이름·열은 지표 표에서 단위로 찾는다. 이름 기대값은 test_tool_declarations.py)
WIND, CLOUD = (next(x for x in metrics.WEATHER_OUTPUT_METRICS if x.unit == unit) for unit in ("m/s", "할"))


def _call(frames, **args):
    result = registry.call("get_weather", args, frames)
    assert isinstance(result, ToolResult), result
    return result


def _has_digit(text):
    return any(ch.isdigit() for ch in text)


@pytest.fixture
def rain_frames(make_frames, weather_row):
    # 1/1 비 없음(0), 1/2 3, 1/3 7, 1/4 3 (값이 같은 날 둘)
    rows = [weather_row(f"2024-01-0{d}", {RAIN: v}) for d, v in ((1, "0"), (2, "3"), (3, "7"), (4, "3"))]
    return make_frames([], weather_rows=rows)


@pytest.mark.parametrize(
    ("how", "label", "value"),
    [("sum", "합계", 13.0), ("mean", "평균", 3.25), ("max", "최댓값", 7.0), ("min", "최솟값", 0.0)],
)
def test_aggregations_and_labels(rain_frames, how, label, value):
    result = _call(rain_frames, metric="강수량", aggregation=how, start_date="2024-01-01", end_date="2024-01-04")
    (row,) = result.values
    assert (row.label, row.value, row.unit, row.observed_days) == (label, value, "mm", 4)  # 비 없음(0)도 값이다
    assert row.formula == f"{how}(강수량_mm) over 일자"
    assert result.coverage == "full" and result.usage.excluded_days == ()


def test_max_min_return_the_day_and_ties_use_earliest(rain_frames):
    top = _call(rain_frames, metric="강수량", aggregation="max", start_date="2024-01-01", end_date="2024-01-04")
    assert (str(top.values[0].period_start), str(top.values[0].period_end)) == ("2024-01-03", "2024-01-03")
    assert not any("가장 이른" in n for n in top.notes)
    tied = make_tie = _call(
        rain_frames, metric="강수량", aggregation="min", start_date="2024-01-02", end_date="2024-01-04"
    )
    assert tied.values[0].value == 3.0 and str(tied.values[0].period_start) == "2024-01-02"  # 1/2와 1/4 동률
    assert any("가장 이른" in n for n in make_tie.notes)


def test_sum_mean_cover_the_requested_period(rain_frames):
    result = _call(rain_frames, metric="강수량", aggregation="sum", start_date="2024-01-01", end_date="2024-01-04")
    assert (str(result.values[0].period_start), str(result.values[0].period_end)) == ("2024-01-01", "2024-01-04")


def test_one_value_per_date_even_with_repeated_rows(make_frames, weather_row):
    frames = make_frames([], weather_rows=[weather_row("2024-02-01", {RAIN: "5"})] * 3)
    result = _call(frames, metric="강수량", aggregation="sum", start_date="2024-02-01", end_date="2024-02-01")
    assert result.values[0].value == 5.0 and result.values[0].observed_days == 1  # 행 수만큼 합산하지 않는다
    assert result.evidence[0].row_count == 3  # 읽은 행은 그대로 센다


def test_blank_values_are_excluded_not_zero(make_frames, weather_row):
    rows = [
        weather_row("2024-03-01", {IRR: "10"}),
        weather_row("2024-03-02", {IRR: ""}),  # 행은 있지만 값이 빔
        weather_row("2024-03-03", {IRR: "20"}),
    ]
    result = _call(
        make_frames([], weather_rows=rows),
        metric="일사량",
        aggregation="mean",
        start_date="2024-03-01",
        end_date="2024-03-03",
    )
    assert result.values[0].value == 15.0 and result.values[0].observed_days == 2  # (10 + 20) / 2, 0으로 채우지 않음
    assert [(e.reason, e.days) for e in result.usage.excluded_days] == [("metric_missing", 1)]
    assert result.coverage == "partial" and any("영으로 채우지 않고" in n for n in result.notes)


def test_days_without_rows_are_excluded(make_frames, weather_row):
    rows = [weather_row("2024-04-01", {TEMP: "10"}), weather_row("2024-04-04", {TEMP: "20"})]  # 4/2·4/3 행 없음
    result = _call(
        make_frames([], weather_rows=rows),
        metric="평균기온",
        aggregation="mean",
        start_date="2024-04-01",
        end_date="2024-04-05",
    )
    assert result.values[0].value == 15.0
    assert [(e.reason, e.days) for e in result.usage.excluded_days] == [("no_row", 3)]  # 4/2, 4/3, 4/5
    assert result.coverage == "partial" and any("행이 없는 날" in n for n in result.notes)
    assert result.to_dict()["usage"]["excluded_days"] == [{"reason": "no_row", "days": 3}]


def test_no_values_is_none(make_frames, weather_row):
    frames = make_frames([], weather_rows=[weather_row("2024-05-01", {SUN: ""})])
    result = _call(frames, metric="일조시간", aggregation="sum", start_date="2024-05-01", end_date="2024-05-02")
    assert result.coverage == "none" and result.values == ()
    assert sorted((e.reason, e.days) for e in result.usage.excluded_days) == [("metric_missing", 1), ("no_row", 1)]
    outside = _call(frames, metric="일조시간", aggregation="sum", start_date="2027-01", end_date="2027-02")
    assert outside.coverage == "none" and outside.evidence[0].row_count == 0
    assert outside.evidence[0].filter == "지원 기간과 겹치지 않음"


def test_wind_cloud_snow_are_outputs_with_v10_units(make_frames, weather_row):
    """06 v1.0 단위(m/s·할·cm)로 풍속·전운량·적설 값을 낸다(주최 측 회신 2026-10-29: 거부 대상 아님)."""
    rows = [
        weather_row("2024-01-01", {WIND.column: "2.0", CLOUD.column: "8.0", "적설최대_cm": "3.0"}),
        weather_row("2024-01-02", {WIND.column: "4.0", CLOUD.column: "2.0", "적설최대_cm": ""}),
    ]
    frames = make_frames([], weather_rows=rows)
    period = {"start_date": "2024-01-01", "end_date": "2024-01-02"}
    wind = _call(frames, metric=WIND.name, aggregation="mean", **period).values[0]
    cloud = _call(frames, metric=CLOUD.name, aggregation="mean", **period).values[0]
    snow = _call(frames, metric="적설", aggregation="max", **period).values[0]
    assert (wind.value, wind.unit, cloud.value, cloud.unit) == (3.0, "m/s", 5.0, "할")
    assert (snow.value, snow.unit, snow.observed_days) == (3.0, "cm", 1)


def test_snow_blank_days_are_no_record_not_zero(make_frames, weather_row):
    """적설 빈 날은 기록 없음이다. 0으로 채우지 않고, 기록이 하나도 없으면 값 없이 그 사실을 숫자 없는 문장으로 알린다."""
    rows = [weather_row(f"2024-07-0{d}", {"적설최대_cm": ""}) for d in (1, 2, 3)]
    frames = make_frames([], weather_rows=[*rows, weather_row("2024-12-01", {"적설최대_cm": "1.5"})])
    none = _call(frames, metric="적설", aggregation="sum", start_date="2024-07-01", end_date="2024-07-03")
    assert none.values == () and none.coverage == "none"
    assert any("기록이 없다" in n for n in none.notes) and not any(_has_digit(n) for n in none.notes)
    some = _call(frames, metric="적설", aggregation="mean", start_date="2024-07-01", end_date="2024-12-01")
    assert some.values[0].value == 1.5  # 빈 날을 0으로 넣었다면 평균이 작아진다
    assert any("기록 없음" in n for n in some.notes) and not any(_has_digit(n) for n in some.notes)
    blank_rain = _call(
        make_frames([], weather_rows=[weather_row("2024-07-01", {RAIN: ""})]),
        metric="강수량", aggregation="sum", start_date="2024-07-01", end_date="2024-07-01",
    )  # fmt: skip
    assert not any("기록" in n for n in blank_rain.notes)  # 적설이 아닌 지표에는 붙지 않는다


def test_usage_reports_weather_and_irradiance_use(rain_frames):
    rain = _call(rain_frames, metric="강수량", aggregation="sum", start_date="2024-01-01", end_date="2024-01-04")
    assert (rain.usage.weather_requested, rain.usage.irradiance_requested) == (True, False)
    assert rain.usage.metrics == ("강수량",) and rain.usage.facilities == () and rain.members is None
    irradiance = _call(rain_frames, metric="일사량", aggregation="sum", start_date="2024-01-01", end_date="2024-01-04")
    assert (irradiance.usage.weather_requested, irradiance.usage.irradiance_requested) == (True, True)
    assert str(irradiance.usage.start) == "2024-01-01" and str(irradiance.usage.end) == "2024-01-04"


def test_period_is_clipped_to_supported_range(make_frames, weather_row):
    # 제공 기상 파일에는 2023-11-01 앞의 행이 있지만 공통 지원 범위(2023-11-01~)로 자르기로 했다(OUT_OF_SCOPE 정의와 같음, 2026-10-28)
    rows = [weather_row("2023-10-31", {RAIN: "100"}), weather_row("2023-11-01", {RAIN: "1"})]
    result = _call(
        make_frames([], weather_rows=rows),
        metric="강수량",
        aggregation="sum",
        start_date="2023-10-01",
        end_date="2023-11-01",
    )
    assert result.values[0].value == 1.0 and result.usage.clipped and result.coverage == "partial"
    assert str(result.usage.start) == "2023-11-01" and any("잘랐다" in n for n in result.notes)


def test_evidence_contract(rain_frames):
    result = _call(rain_frames, metric="강수량", aggregation="sum", start_date="2024-01", end_date="2024-01")
    (evidence,) = result.evidence
    assert evidence.source_file == "02_보령ASOS_일별집계.csv"
    assert evidence.filter == "2024-01-01<=일자<=2024-01-31" and evidence.columns == ("일자", "강수량_mm")
    assert evidence.row_count == 4
    out = result.to_dict()
    assert out["tool"] == "get_weather" and out["members"] is None and out["diagnostics"] == []


def test_notes_have_no_numbers(make_frames, weather_row):
    """notes는 요약에 옮겨질 수 있으므로 숫자를 담지 않는다. 모든 분기를 한 번에 낸다."""
    rows = [
        weather_row("2023-11-01", {RAIN: "2"}),
        weather_row("2023-11-02", {RAIN: ""}),
        weather_row("2023-11-04", {RAIN: "2"}),  # 11/03 행 없음
    ]
    result = _call(
        make_frames([], weather_rows=rows),
        metric="강수량",
        aggregation="max",
        start_date="2023-10-01",
        end_date="2023-11-04",
    )
    assert result.usage.clipped and len(result.notes) == 4  # 결측 · 행 없음 · 잘림 · 동률
    assert not any(_has_digit(n) for n in result.notes)


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_matches_existing_function_and_04_columns():
    """기존 weather_daily와 같은 값(회귀 무변), 04의 기상 열을 날짜당 한 번만 센 값과도 같다(02와 04가 같은 기상)."""
    from watt_data.query.calculations import weather_daily
    from watt_data.query.frames import load_frames

    frames = load_frames()
    start, end = "2024-04-01", "2025-09-30"
    old = weather_daily(list(frames.weather), start, end).value
    pairs = {"강수량": "precipitation", "일조시간": "sunshine", "일사량": "irradiance", "평균기온": "temperature"}
    for metric, key in pairs.items():
        mean = _call(frames, metric=metric, aggregation="mean", start_date=start, end_date=end).values[0].value
        assert mean == old[key], metric
    by_day = {r["일자"]: r for r in frames.integrated if start <= r["일자"] <= end}
    for metric, column in (("강수량", "강수량_mm"), ("평균기온", "평균기온_C"), ("일사량", "일사합_MJm2")):
        got = _call(frames, metric=metric, aggregation="sum", start_date=start, end_date=end).values[0].value
        assert got == pytest.approx(sum(float(r[column]) for r in by_day.values() if r[column].strip()), rel=1e-9)
