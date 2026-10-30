"""조건 묶음(`condition_metric`·`operator`·`threshold`): 조건을 만족한 날 고르기. 순위·조건부 집계 도구가 같이 쓴다.

확정 스키마 7절·9절 규칙:
- 조건 항목은 02(기상 9종)·03(SMP)에서 날짜당 한 값으로 읽는다. 적설은 조건으로 쓰지 않는다(빈 날이 기록 없음이라서).
- 조건 값이 없는 날(행이 없거나 값이 빔)은 판단할 수 없다. 만족한 날에도 아닌 날에도 넣지 않고 그 일수를 남긴다.
- 연산자는 `>=`·`>`·`<=`·`<`이고 기준값은 조건 항목의 단위다.
- 근거에는 조건식을 `filter`에, 조건 열을 `columns`에 적는다(주최 측 회신 2026-10-29).

근거 행 수(조건부 근거 합의 2026-10-29): `row_count` = 그 `filter`가 선택하는 원천 행 수. 조건 근거는 두 줄이다 —
조건 만족일(`filter`에 조건식, 행 수 = 만족한 날)과 조건 값이 있는 날(행 수 = 판단한 날). 02·03은 날짜당 한 행이다.
대상 근거(01·02·03)는 `filter`에 `DaySelection.text`를 덧붙이고 만족일의 행만 센다.

판단하지 못한 날 중 조건 지표 제공 기간(지원 기간 전체 기준, `availability.supported_span`) 밖인 날은 `outside_span`으로
따로 센다(기간 규칙 결측: 일사 관측 시작 전, 2026년 기상). 나머지는 기간 중간 결측이다(조건부 근거 합의 v0.5).
"""

from __future__ import annotations

import operator
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from . import metrics as m
from .availability import supported_span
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
    `missing`: 값이 없어 판단하지 못한 날 수(= 기간 달력일 − `judged`, 행 없음 + 값 빔),
    `outside_span`: `missing` 중 조건 지표 제공 기간(`span`) 밖인 날 수."""

    matched: frozenset[str]
    judged: int
    missing: int
    outside_span: int = 0
    span: tuple[date, date] | None = None

    @property
    def excluded(self) -> tuple[ExcludedDays, ...]:
        return (ExcludedDays("condition_missing", self.missing),) if self.missing else ()


@dataclass(frozen=True)
class DaySelection:
    """대상 계산을 조건 만족일로 한정할 때 쓰는 날짜와, 대상 근거 `filter`에 덧붙일 문구."""

    days: frozenset[str]
    text: str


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
    span = supported_span(frames, metric.name)
    outside = _outside(window, span)
    return ConditionDays(matched, len(series.values), series.metric_missing + series.no_row, outside, span)


def _outside(window: Period | None, span: tuple[date, date] | None) -> int:
    """`window` 중 제공 기간 밖인 달력일. 제공 기간이 없으면 전부."""
    if window is None:
        return 0
    days = (window.start + timedelta(days=offset) for offset in range(window.days))
    return sum(1 for current in days if span is None or not span[0] <= current <= span[1])


def day_selection(condition: Condition, days: ConditionDays) -> DaySelection:
    """예: `일자 ∈ 조건 만족일(02 강수량_mm >= 20)`."""
    return DaySelection(days.matched, f"{COL_DATE} ∈ 조건 만족일({condition.metric.source} {condition.expression})")


def condition_evidence(
    frames: Frames, condition: Condition, window: Period | None, days: ConditionDays
) -> tuple[Evidence, Evidence]:
    """조건 근거 두 줄: (조건 만족일, 조건 값이 있는 날). 찾은 날이 없어도 0행 줄을 남긴다."""
    metric = condition.metric
    file_name, columns, period = frames.file_name(metric.source), (COL_DATE, metric.column or ""), period_filter(window)
    return (
        Evidence(file_name, f"{period} and {condition.expression}", columns, len(days.matched)),
        Evidence(file_name, f"{period} and {metric.column} 값 있음", columns, days.judged),
    )
