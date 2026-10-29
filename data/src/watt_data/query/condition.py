"""조건 묶음(`condition_metric`·`operator`·`threshold`): 조건을 만족한 날 고르기. 순위·조건부 집계 도구가 같이 쓴다.

확정 스키마 7절·9절 규칙:
- 조건 항목은 02(기상 9종)·03(SMP)에서 날짜당 한 값으로 읽는다. 적설은 조건으로 쓰지 않는다(빈 날이 기록 없음이라서).
- 조건 값이 없는 날(행이 없거나 값이 빔)은 판단할 수 없다. 만족한 날에도 아닌 날에도 넣지 않고 그 일수를 남긴다.
- 연산자는 `>=`·`>`·`<=`·`<`이고 기준값은 조건 항목의 단위다.
- 근거에는 조건식을 `filter`에, 조건 열을 `columns`에 적는다(주최 측 회신 2026-10-29).
"""

from __future__ import annotations

import operator
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from . import metrics as m
from .common import Evidence, ExcludedDays
from .date_series import period_filter, read_series
from .frames import COL_DATE, Frames
from .selection import Period

COMPARE = {">=": operator.ge, ">": operator.gt, "<=": operator.le, "<": operator.lt}
NOTE_CONDITION_MISSING = "조건 항목 값이 없는 날은 조건을 판단할 수 없어 뺐다"
NOTE_NO_MATCH = "조건을 만족한 날이 없다"


@dataclass(frozen=True)
class Condition:
    metric: m.Metric
    operator: str
    threshold: float

    @property
    def expression(self) -> str:
        """근거 `filter`에 적는 조건식. 열 이름을 쓴다(예: `일사합_MJm2 >= 10`)."""
        threshold = int(self.threshold) if self.threshold.is_integer() else self.threshold
        return f"{self.metric.column} {self.operator} {threshold}"


@dataclass(frozen=True)
class ConditionDays:
    """조건 판정 결과. `matched`: 조건을 만족한 날(ISO), `judged`: 조건 값이 있어 판단한 날 수,
    `missing`: 값이 없어 판단하지 못한 날 수, `rows_read`: 읽은 02·03 행 수(근거 `row_count`)."""

    matched: frozenset[str]
    judged: int
    missing: int
    rows_read: int

    @property
    def excluded(self) -> tuple[ExcludedDays, ...]:
        return (ExcludedDays("condition_missing", self.missing),) if self.missing else ()


def condition_from(args: Mapping[str, Any]) -> Condition | None:
    """검사를 통과한 인자에서 조건을 꺼낸다. 조건 인자가 없으면 None(셋 중 일부만 오는 경우는 registry가 막는다)."""
    name = args.get("condition_metric")
    if name is None:
        return None
    return Condition(m.METRICS[name], args["operator"], float(args["threshold"]))


def condition_days(frames: Frames, condition: Condition, window: Period | None) -> ConditionDays:
    metric = condition.metric
    series = read_series(frames.weather if metric.source == m.WEATHER else frames.smp, metric.column or "", window)
    compare = COMPARE[condition.operator]
    matched = frozenset(day for day, value in series.values.items() if compare(value, condition.threshold))
    return ConditionDays(matched, len(series.values), series.metric_missing + series.no_row, series.rows_read)


def condition_evidence(frames: Frames, condition: Condition, window: Period | None, days: ConditionDays) -> Evidence:
    metric = condition.metric
    filter_text = f"{period_filter(window)} and {condition.expression}"
    return Evidence(frames.file_name(metric.source), filter_text, (COL_DATE, metric.column or ""), days.rows_read)
