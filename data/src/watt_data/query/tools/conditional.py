"""`get_conditional_summary` — 기상·SMP 조건 1개를 만족한 날만 골라 대상 항목 집계.

순서는 조건 적용 → 하루 값 계산 → 집계다. 조건 값이 없는 날은 판단할 수 없어 빼고 `condition_missing`으로 남긴다.
만족한 날이 없거나 값이 하나도 없으면 값을 만들지 않고 `coverage=none`.

집계(데이터사전 계산 관례):
- 발전량·추정정산액 `sum`은 만족한 날의 일별 값 합, `mean`은 날짜별 설비 합의 날짜 평균("일 발전량 평균")이다.
  `max`·`min`도 같은 하루 값으로 고른다. 설비가 빠진 날도 있는 행만 더한다(`get_generation`·`get_settlement` 기간
  합계·순위 도구와 같은 기준, 주최 측 회신 2026-10-29). 고른 날의 행은 `missing_facilities`에 그날 행이 없는 설비를 담는다.
- 이용률 `mean`은 만족한 날의 설비-일 행 단순평균 × 100(날짜 평균의 평균이 아님). `max`·`min`은 날짜별 평균 중 최댓값·최솟값.
  이용률 합계는 뜻이 없어 입력 오류로 돌려준다.
- 기상·SMP는 만족한 날의 날짜당 한 값으로 집계한다.

반환: 집계 값 한 줄(`max`·`min`이면 그 날짜), 조건을 만족한 일수, 조건 값이 있어 판단한 일수(단위 `일`).
일수는 `usage.day_counts`에도 있다. 과도기에 values의 일수 두 행과 함께 있으며, figures 계약상 `day_counts`가 있으면
일수는 거기서만 인용하고 단위가 `일`인 values 행은 figures 후보에서 뺀다(조건부 근거 합의 2026-10-29). values 두 행은
답 조립이 `day_counts`를 읽기 시작하면 뺀다.
근거: 대상 근거(`filter`에 조건 만족일, 그 날의 행만 셈) + 조건 근거 두 줄(조건 만족일, 조건 값이 있는 날).
"""

from __future__ import annotations

from datetime import date

from .. import metrics as m
from ..common import ToolError, ToolResult, ValueRow
from ..condition import (
    NOTE_CONDITION_MISSING,
    NOTE_NO_MATCH,
    Condition,
    condition_days,
    condition_evidence,
    day_selection,
)
from ..csv_io import number
from ..daily_values import COL_UTILIZATION, DailyValues, daily_usage, daily_values
from ..date_series import AGGREGATION_LABELS, aggregate
from ..day_counts import day_counts
from ..declaration import (
    AGGREGATION,
    CONDITION_METRIC,
    FACILITY_IDS,
    OPERATOR,
    PERIOD,
    PERIOD_REQUIRED,
    THRESHOLD,
    Tool,
    ToolCall,
    ToolSpec,
    enum,
    frozen,
)
from ..facility_days import facility_coverage, facility_notes
from ..frames import COL_DATE, Frames
from ..selection import Period
from .daily_notes import metric_notes

SPEC = ToolSpec(
    name="get_conditional_summary",
    description=(
        "기상·SMP 조건 1개를 만족한 날만 골라 대상 항목을 집계한다. "
        "조건 항목 값이 없는 날은 판단할 수 없어 제외하고 그 일수를 알려 준다."
    ),
    properties=frozen(
        {
            "target_metric": enum(m.names(m.OUTPUT_METRICS), "집계할 항목"),
            "aggregation": AGGREGATION,
            "condition_metric": CONDITION_METRIC,
            "operator": OPERATOR,
            "threshold": THRESHOLD,
            **PERIOD,
            "facility_ids": FACILITY_IDS,
        }
    ),
    required=("target_metric", "aggregation", "condition_metric", "operator", "threshold", *PERIOD_REQUIRED),
)

UTILIZATION = m.FACILITY_METRICS[1]
LABEL_MATCHED, LABEL_JUDGED = "조건 만족 일수", "조건 값이 있는 일수"
NOTE_TIE = "같은 값인 날이 여럿이면 가장 이른 날짜를 골랐다"


def run(call: ToolCall, frames: Frames) -> ToolResult | ToolError:
    target = m.METRICS[call.args["target_metric"]]
    how = call.args["aggregation"]
    if target is UTILIZATION and how == "sum":
        valid = tuple(a for a in m.AGGREGATIONS if a != "sum")
        return ToolError("bad_arguments", "이용률은 합계를 내지 않는다(평균·최댓값·최솟값)", "aggregation", valid)
    condition = Condition(
        m.METRICS[call.args["condition_metric"]], call.args["operator"], float(call.args["threshold"])
    )
    judged = condition_days(frames, condition, call.window)
    daily = daily_values(call, frames, target, day_selection(condition, judged))
    row, shown, tie = _aggregate(daily, target, how, condition, call.window)

    selection = call.selection if target.per_facility else None
    members = call.members if selection else None  # 날짜 값 항목(기상·SMP)은 설비 구성원과 무관하다
    usage = daily_usage(
        call, target, condition, daily, judged, shown, day_counts(call.window, daily, condition, judged)
    )
    evidence = (*daily.evidence, *condition_evidence(frames, condition, call.window, judged))
    notes = (
        *metric_notes(target, daily, len(call.members.included) if call.members else 0, judged),
        *((NOTE_CONDITION_MISSING,) if judged.missing else ()),
        # 판단한 날이 없으면 "만족한 날이 없다"고 하지 않는다(결측 안내만)
        *((NOTE_NO_MATCH,) if judged.judged and not judged.matched else ()),
        *((NOTE_TIE,) if tie else ()),
        *facility_notes(usage),
    )
    if row is None or call.window is None:
        return ToolResult(SPEC.name, (), evidence, usage, "none", members, notes)
    bounds = (call.window.start, call.window.end)
    expression, matched_at = condition.expression, len(daily.evidence)  # 조건 근거 두 줄(만족일, 값 있는 날)의 위치
    counts = (
        ValueRow(
            LABEL_MATCHED,
            float(len(judged.matched)),
            "일",
            f"count({COL_DATE}) where {expression}",
            None,
            *bounds,
            evidence=matched_at,
        ),
        ValueRow(
            LABEL_JUDGED,
            float(judged.judged),
            "일",
            f"count({COL_DATE}) where {condition.metric.column} 값 있음",
            None,
            *bounds,
            evidence=matched_at + 1,
        ),
    )
    # 조건 값이 없어 뺀 날도 만족했을 수 있으므로 뺀 날이 하나라도 있으면 partial
    partial = bool(usage.excluded_days) or (facility_coverage(call, True) == "partial" if selection else call.clipped)
    return ToolResult(SPEC.name, (row, *counts), evidence, usage, "partial" if partial else "full", members, notes)


def _aggregate(
    daily: DailyValues, target: m.Metric, how: str, condition: Condition, window: Period | None
) -> tuple[ValueRow | None, set[str], bool]:
    """집계 한 줄, 그 값이 기댄 날(usage 집계용), 극값 동률 여부. 값이 없으면 (None, 빈 집합, False)."""
    if not daily.values or window is None:
        return None, set(), False
    label, unit, where = AGGREGATION_LABELS[how], daily.unit, f"where {condition.expression}"
    if target is UTILIZATION and how == "mean":
        utils = [util * 100 for row in daily.rows if (util := number(row, COL_UTILIZATION)) is not None]
        formula = f"mean({COL_UTILIZATION}) × 100 over 설비-일 행(용량 가중 없음) {where}"
        row = ValueRow(
            label, sum(utils) / len(utils), unit, formula, None, window.start, window.end, None, len(daily.values)
        )
        return row, set(daily.values), False
    result = aggregate(daily.values, how)
    formula = f"{how}({daily.formula}) {where}"
    if result.day is None:
        row = ValueRow(label, result.value, unit, formula, None, window.start, window.end, None, len(daily.values))
        return row, set(daily.values), False
    day = date.fromisoformat(result.day)
    missing = daily.missing_facilities.get(result.day, ())
    return (
        ValueRow(
            label, result.value, unit, formula, None, day, day, None, len(daily.values), missing_facilities=missing
        ),
        {result.day},
        result.tie,
    )


TOOL = Tool(SPEC, run)
