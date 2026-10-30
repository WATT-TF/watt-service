"""지표별 데이터 제공 기간: 요청 기간 안에서 그 지표 값이 있는 날짜(`refuse` 대안·판정기 공용).

- 열이 있는 지표: 원천 파일에서 그 열 값이 있는(빈 값·NaN 아님) 날.
- 계산 지표: 입력 지표 값이 모두 있는 날(교집합). 추정정산액 = 발전량·SMP, 효율 = 발전량·일사량.
- `sparse` 지표(적설): 빈 날이 결측이 아니라 "기록 없음"이라 값이 없어도 원천 파일에 행이 있으면 제공 기간으로 센다.
- `supported_span`: 지원 기간 전체 기준 제공 기간. 요청 기간과 독립이다(판정기의 기간 규칙·`outside_span` 공용,
  조건부 근거 합의 v0.5 4절 "제공 기간 경계"). 요청 기간으로 구하면 부분관측일이 기간 규칙 결측으로 잘못 분류된다.

설비별 데이터 기간(짧은 이력)은 여기서 다루지 않는다(`Frames.facility_periods`).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from functools import lru_cache

from . import metrics as m
from .csv_io import number
from .frames import COL_DATE, Frames, Row
from .records import AvailableItem
from .selection import SUPPORTED_END, SUPPORTED_START, Period

_IRRADIANCE = next(x for x in m.WEATHER_OUTPUT_METRICS if m.uses_irradiance(x))
# 열이 없는 계산 지표의 입력 지표. 입력 값이 모두 있는 날만 계산할 수 있다
DERIVED_INPUTS: dict[str, tuple[m.Metric, ...]] = {
    m.FACILITY_METRICS[2].name: (m.FACILITY_METRICS[0], m.SMP_METRIC),
    **{x.name: (m.FACILITY_METRICS[0], _IRRADIANCE) for x in m.EFFICIENCY_METRICS},
}
_UNMAPPED = [x.name for x in m.METRICS.values() if x.column is None and x.name not in DERIVED_INPUTS]
if _UNMAPPED:
    raise RuntimeError(f"입력 지표를 정하지 않은 계산 지표: {_UNMAPPED}")


def metric_days(frames: Frames, metric: m.Metric, window: Period) -> set[date]:
    """`window` 안에서 `metric`을 계산할 수 있는 날짜."""
    inputs = DERIVED_INPUTS.get(metric.name, (metric,))
    return set.intersection(*(_days(_rows(frames, x.source), x.column, window, x.sparse) for x in inputs))


def metric_span(frames: Frames, metric: m.Metric, window: Period) -> tuple[date, date] | None:
    """`window` 안에서 `metric`의 제공 기간(첫날·마지막 날). 하나도 없으면 None."""
    days = metric_days(frames, metric, window)
    return (min(days), max(days)) if days else None


@lru_cache(maxsize=64)
def supported_span(frames: Frames, metric_name: str) -> tuple[date, date] | None:
    """지원 기간 전체에서 `metric_name`의 제공 기간(값이 있는 첫날·마지막 날). 하나도 없으면 None."""
    return metric_span(frames, m.METRICS[metric_name], Period(SUPPORTED_START, SUPPORTED_END))


def available_items(frames: Frames, window: Period) -> tuple[AvailableItem, ...]:
    """출력 지표마다 `window` 안의 제공 기간. 값이 하나도 없는 지표는 뺀다(`refuse` 대안)."""
    items = []
    for metric in m.OUTPUT_METRICS:
        span = metric_span(frames, metric, window)
        if span:
            items.append(AvailableItem(metric.name, *span))
    return tuple(items)


def _rows(frames: Frames, source: str) -> tuple[Row, ...]:
    return {m.GENERATION: frames.generation, m.WEATHER: frames.weather, m.SMP: frames.smp}[source]


def _days(rows: Iterable[Row], column: str | None, window: Period, sparse: bool) -> set[date]:
    days = set()
    for row in rows:
        day = (row.get(COL_DATE) or "").strip()
        value = number(row, column) if column else None
        if day and (sparse or (value is not None and value == value)):
            current = date.fromisoformat(day)
            if window.start <= current <= window.end:
                days.add(current)
    return days
