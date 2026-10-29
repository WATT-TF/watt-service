"""날짜당 값 하나인 일별 표(02 기상, 03 SMP)에서 항목 하나를 읽고 집계하는 공용 처리.

설비 수만큼 행이 반복되는 04가 아니라 02·03에서 바로 읽으므로 같은 날을 중복해서 세지 않는다(날짜당 1행).
값이 빈 날과 행이 없는 날은 0으로 채우지 않고 빼서 그 일수를 사유와 함께 남긴다.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from . import metrics as m
from .common import Coverage, Evidence, ExcludedDays, ValueRow
from .csv_io import number
from .frames import COL_DATE, Row
from .selection import Period

# 집계 방법 → 값 이름. 같은 이름을 쓰는 곳이 한 군데이도록 여기에 둔다
AGGREGATION_LABELS = {"sum": "합계", "mean": "평균", "max": "최댓값", "min": "최솟값"}


@dataclass(frozen=True)
class DaySeries:
    """요청 기간의 날짜별 값.

    - `values`: 값이 있는 날만(날짜 오름차순 ISO 문자열 → 값)
    - `metric_missing`: 행은 있지만 값이 빈 날 수, `no_row`: 행이 없는 날 수
    - `rows_read`: 기간 안에서 읽은 행 수(근거 `row_count`)
    - `days_with_row`: 기간 안에서 행이 있는 날(값이 비어도 포함). 후보 날만 따로 셀 때 빈 날과 행 없는 날을 가른다
    """

    rows_read: int
    values: Mapping[str, float]
    metric_missing: int = 0
    no_row: int = 0
    days_with_row: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Aggregate:
    """집계 값. max·min이면 그 값이 나온 날(동률이면 가장 이른 날)과 동률 여부."""

    value: float
    day: str | None = None
    tie: bool = False


def read_series(rows: Sequence[Row], column: str, window: Period | None) -> DaySeries:
    """`window`(양끝 포함)의 `column` 값. 같은 날 행이 여러 개여도 날짜당 하나로 센다."""
    if window is None:
        return DaySeries(0, {})
    lo, hi = window.start.isoformat(), window.end.isoformat()
    in_window = [row for row in rows if lo <= row.get(COL_DATE, "") <= hi]
    by_day = {row[COL_DATE]: row for row in in_window}
    values: dict[str, float] = {}
    for day in sorted(by_day):
        value = number(by_day[day], column)
        if value is not None and not math.isnan(value):
            values[day] = value
    return DaySeries(
        rows_read=len(in_window),
        values=values,
        metric_missing=len(by_day) - len(values),
        no_row=max(window.days - len(by_day), 0),
        days_with_row=frozenset(by_day),
    )


def aggregate(values: Mapping[str, float], how: str) -> Aggregate:
    """`how`(sum·mean·max·min)로 집계. 값이 하나도 없으면 호출하지 않는다."""
    if how == "sum":
        return Aggregate(sum(values.values()))
    if how == "mean":
        return Aggregate(sum(values.values()) / len(values))
    if how not in ("max", "min"):
        raise ValueError(f"지원하지 않는 집계: {how}")
    best = (max if how == "max" else min)(values.values())
    days = [day for day, value in values.items() if value == best]  # values는 날짜 오름차순
    return Aggregate(best, days[0], len(days) > 1)


def aggregate_row(
    series: DaySeries, how: str, unit: str, column: str, window: Period | None
) -> tuple[ValueRow, Aggregate]:
    """집계 한 줄. max·min은 그 값의 날짜를 기간 시작·끝에 함께 담는다. `observed_days` = 값이 있는 날 수."""
    result = aggregate(series.values, how)
    formula = f"{how}({column}) over {COL_DATE}"
    if result.day is not None:
        day = date.fromisoformat(result.day)
        row = ValueRow(AGGREGATION_LABELS[how], result.value, unit, formula, None, day, day, None, len(series.values))
    else:
        start, end = (window.start, window.end) if window else (None, None)
        row = ValueRow(AGGREGATION_LABELS[how], result.value, unit, formula, None, start, end, None, len(series.values))
    return row, result


def excluded_days(series: DaySeries) -> tuple[ExcludedDays, ...]:
    result = []
    if series.metric_missing:
        result.append(ExcludedDays("metric_missing", series.metric_missing))
    if series.no_row:
        result.append(ExcludedDays("no_row", series.no_row))
    return tuple(result)


def series_coverage(series: DaySeries, clipped: bool) -> Coverage:
    """값이 없으면 none. 기간이 잘렸거나 값 없이 뺀 날이 있으면 partial, 모든 날에 값이 있으면 full."""
    if not series.values:
        return "none"
    return "partial" if clipped or series.metric_missing or series.no_row else "full"


def series_notes(series: DaySeries, clipped: bool, tie: bool) -> tuple[str, ...]:
    """숫자 없는 문장만 쓴다(요약에 옮겨져도 숫자 추적이 끊기지 않게). 기간·일수는 `usage`에 있다."""
    notes = []
    if series.metric_missing:
        notes.append("항목 값이 비어 있는 날은 영으로 채우지 않고 계산에서 뺐다")
    if series.no_row:
        notes.append("제공 자료에 행이 없는 날은 계산에서 뺐다")
    if clipped:
        notes.append("요청 기간을 제공 데이터 기간으로 잘랐다")
    if tie:
        notes.append("같은 값인 날이 여럿이면 가장 이른 날짜를 골랐다")
    return tuple(notes)


def sparse_notes(metric: m.Metric, has_rows: bool, *, empty: bool) -> tuple[str, ...]:
    """관측된 날만 값이 있는 지표(적설). 빈 날은 결측이 아니라 기록 없음이며 영으로 채우지 않는다(숫자 없는 문장)."""
    if not metric.sparse or not has_rows:
        return ()
    if empty:
        return (f"요청 기간에 {metric.name} 기록이 없다(빈 날을 영으로 채우지 않았다)",)
    return (f"{metric.name}은 관측된 날만 값이 있어 빈 날은 기록 없음으로 보고 계산에서 뺐다",)


def period_filter(window: Period | None) -> str:
    """근거(`evidence.filter`)에 쓰는 사람이 읽을 수 있는 기간 조건."""
    return f"{window.start}<=일자<={window.end}" if window else "지원 기간과 겹치지 않음"


def series_evidence(file_name: str, column: str, series: DaySeries, window: Period | None) -> Evidence:
    return Evidence(file_name, period_filter(window), (COL_DATE, column), series.rows_read)
