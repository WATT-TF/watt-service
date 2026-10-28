"""tools/smp.py `get_smp`: 날짜 단순평균·최고/최저일·종류별 열·결측 제외 (합성 데이터 + 04 대조)."""

from __future__ import annotations

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import registry
from watt_data.query.common import ToolResult

WEEKDAY, WEIGHTED, SIMPLE, HIGH, LOW = (
    "SMP_주간평균_07to18",
    "SMP_일가중평균_KPX",
    "SMP_단순평균",
    "SMP_최대",
    "SMP_최소",
)


def _call(frames, **args):
    result = registry.call("get_smp", args, frames)
    assert isinstance(result, ToolResult), result
    return result


def _by_label(result):
    return {v.label: v for v in result.values}


@pytest.fixture
def smp_frames(make_frames, smp_row):
    days = [
        ("2024-06-01", "100", "50"),
        ("2024-06-02", "140", "80"),
        ("2024-06-03", "100", "20"),
        ("2024-06-04", "90", "80"),
    ]
    rows = [
        smp_row(day, {WEEKDAY: w, SIMPLE: s, HIGH: str(float(w) + 10), LOW: str(float(s) - 10)}) for day, w, s in days
    ]
    return make_frames([], smp_rows=rows)


def test_mean_high_low(smp_frames):
    result = _call(smp_frames, kind="주간평균", start_date="2024-06-01", end_date="2024-06-04")
    values = _by_label(result)
    assert (values["기간 평균"].value, values["기간 평균"].unit, values["기간 평균"].observed_days) == (
        107.5,
        "원/kWh",
        4,
    )
    assert (values["최고일"].value, str(values["최고일"].period_start)) == (140.0, "2024-06-02")
    assert (values["최저일"].value, str(values["최저일"].period_start)) == (90.0, "2024-06-04")
    assert result.coverage == "full" and result.usage.metrics == ("SMP",)
    assert (result.usage.weather_requested, result.usage.irradiance_requested) == (False, False)
    assert result.usage.facilities == () and result.members is None


def test_ties_pick_earliest_day_and_say_so(smp_frames):
    result = _call(smp_frames, kind="주간평균", start_date="2024-06-01", end_date="2024-06-03")
    high = _by_label(result)["최고일"]
    low = _by_label(result)["최저일"]
    assert (high.value, str(high.period_start)) == (140.0, "2024-06-02")
    assert (low.value, str(low.period_start)) == (100.0, "2024-06-01")  # 6/1과 6/3 동률 → 이른 날
    assert any("가장 이른" in n for n in result.notes)


@pytest.mark.parametrize(
    ("kind", "column", "mean"),
    [("주간평균", WEEKDAY, 107.5), ("단순평균", SIMPLE, 57.5), ("최대", HIGH, 117.5), ("최소", LOW, 47.5)],
)
def test_kind_selects_the_column_and_names_it(smp_frames, kind, column, mean):
    result = _call(smp_frames, kind=kind, start_date="2024-06-01", end_date="2024-06-04")
    values = _by_label(result)
    assert values["기간 평균"].value == mean
    assert values["기간 평균"].formula == f"mean({column}) over 일자"  # 사용한 열 이름이 그대로 보인다
    assert result.evidence[0].columns == ("일자", column)


def test_unweighted_by_facility_rows(smp_frames):
    # SMP는 03에서 날짜당 한 값이다. 설비 행 수와 무관하다
    result = _call(smp_frames, kind="주간평균", start_date="2024-06-01", end_date="2024-06-02")
    assert _by_label(result)["기간 평균"].value == 120.0


def test_blank_and_missing_days_are_excluded(make_frames, smp_row):
    rows = [smp_row("2024-07-01", {WEEKDAY: "100"}), smp_row("2024-07-02", {WEEKDAY: ""})]  # 7/3 행 없음
    result = _call(make_frames([], smp_rows=rows), kind="주간평균", start_date="2024-07-01", end_date="2024-07-03")
    assert _by_label(result)["기간 평균"].value == 100.0
    assert sorted((e.reason, e.days) for e in result.usage.excluded_days) == [("metric_missing", 1), ("no_row", 1)]
    assert result.coverage == "partial"


def test_no_values_none_and_clipped_partial(make_frames, smp_row):
    frames = make_frames([], smp_rows=[smp_row("2026-08-31", {WEEKDAY: "150"})])
    clipped = _call(frames, kind="주간평균", start_date="2026-08-31", end_date="2026-12-31")
    assert clipped.usage.clipped and clipped.coverage == "partial" and _by_label(clipped)["기간 평균"].value == 150.0
    empty = _call(frames, kind="주간평균", start_date="2024-01", end_date="2024-01")
    assert empty.coverage == "none" and empty.values == () and empty.evidence[0].row_count == 0


def test_evidence_and_notes_contract(make_frames, smp_row):
    rows = [smp_row("2023-11-01", {WEEKDAY: "100"}), smp_row("2023-11-03", {WEEKDAY: "100"})]
    result = _call(make_frames([], smp_rows=rows), kind="주간평균", start_date="2023-10-01", end_date="2023-11-03")
    (evidence,) = result.evidence
    assert evidence.source_file == "03_SMP_육지_일별집계_시간별포함.csv"
    assert evidence.filter == "2023-11-01<=일자<=2023-11-03" and evidence.row_count == 2
    assert len(result.notes) == 3 and not any(ch.isdigit() for n in result.notes for ch in n)  # 행 없음 · 잘림 · 동률


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
@pytest.mark.parametrize(
    ("start", "end"), [("2023-11-01", "2026-08-31"), ("2025-01-01", "2025-03-31"), ("2026-06-01", "2026-08-31")]
)
def test_matches_04_smp_counted_once_per_date(start, end):
    """04의 SMP 열(설비 행마다 반복)을 날짜당 한 번만 센 값과 같다."""
    from watt_data.query.frames import load_frames

    frames = load_frames()
    by_day = {r["일자"]: float(r["SMP_주간평균_07to18"]) for r in frames.integrated if start <= r["일자"] <= end}
    result = _call(frames, kind="주간평균", start_date=start, end_date=end)
    values = _by_label(result)
    assert values["기간 평균"].value == pytest.approx(sum(by_day.values()) / len(by_day), rel=1e-12)
    assert values["최고일"].value == max(by_day.values()) and values["최저일"].value == min(by_day.values())
    assert values["기간 평균"].observed_days == len(by_day) and result.usage.excluded_days == ()
