"""`get_daily_ranking` — 항목의 날짜별 값 상위·하위 N일(조건 선택).

하루 값은 `daily_values`가 정한다: 여러 설비의 발전량·추정정산액은 날짜별 합, 이용률은 날짜별 평균, 일사 대비 효율 지표
(kwh_per_mj 등)는 그날 설비 발전량 합 ÷ 그날 일사. 조건(`condition`)을 주면 조건을 만족한 날만 후보로 두고(조건 적용 → 값 계산 → 정렬) 조건 값이 없는 날은
판단할 수 없어 뺀다. 같은 값이면 날짜 오름차순이고 순위는 1부터 이어진다. 계산할 수 있는 날이 n보다 적으면 있는 만큼 낸다.

반환: 순위 행 하나가 하루다(라벨·기간 = 그 날짜, `observed_days` = 하루). `usage.metrics`는 [순위 항목, 조건 항목] 순이다.
발전량 영·단위 보정 행·기여 설비는 **돌려준 날**의 01 행 기준이다(답에 나가는 수치가 기댄 행).
"""

from __future__ import annotations

from datetime import date

from .. import metrics as m
from ..common import ToolResult, Usage, ValueRow
from ..condition import (
    NOTE_CONDITION_MISSING,
    NOTE_NO_MATCH,
    Condition,
    ConditionDays,
    condition_days,
    condition_evidence,
    condition_from,
)
from ..csv_io import number
from ..daily_values import DailyValues, daily_values
from ..date_series import sparse_notes
from ..declaration import (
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
from ..facility_days import facility_coverage, facility_notes, used_facility_ids
from ..frames import COL_DATE, COL_GENERATION, COL_UNIT_FLAG, Frames
from .capacity import NOTE_EXCLUDED, NOTE_EXCLUDED_PER_CAPACITY, NOTE_GROUP, NOTE_SIMPLE, NOTE_UTIL_BLANK
from .settlement import NOTE_ESTIMATE, NOTE_SMP_MISSING

SPEC = ToolSpec(
    name="get_daily_ranking",
    description=(
        "항목의 날짜별 값 상위(top)·하위(bottom) n일을 구한다. 여러 설비면 발전량·추정정산액은 날짜별 합, "
        "이용률은 날짜별 평균이다. 동률은 날짜 오름차순. 조건(condition_metric·operator·threshold)은 "
        "셋 다 주거나 셋 다 생략한다."
    ),
    properties=frozen(
        {
            "metric": enum(m.names(m.RANKING_METRICS), "순위를 매길 항목"),
            **PERIOD,
            "facility_ids": FACILITY_IDS,
            "order": enum(m.ORDERS, "top 큰 값부터·bottom 작은 값부터", default=m.ORDERS[0]),
            "n": {
                "type": "integer",
                "minimum": m.RANKING_N_MIN,
                "maximum": m.RANKING_N_MAX,
                "default": m.RANKING_N_DEFAULT,
                "description": "돌려줄 날 수",
            },
            "condition_metric": CONDITION_METRIC,
            "operator": OPERATOR,
            "threshold": THRESHOLD,
        }
    ),
    required=("metric", *PERIOD_REQUIRED),
    all_or_none=(("condition_metric", "operator", "threshold"),),
)

GENERATION, UTILIZATION, SETTLEMENT = m.FACILITY_METRICS
EFFICIENCY = frozenset(m.names(m.EFFICIENCY_METRICS))
EFFICIENCY_EXCLUDED = frozenset({"irradiance_missing", "irradiance_zero", "generation_missing", "capacity_missing"})
# notes는 숫자를 쓰지 않는다(요약에 옮겨져도 숫자 추적이 끊기지 않게). 일수·기간은 usage에 있다
NOTE_TIE = "같은 값인 날이 여럿이면 날짜가 이른 날을 먼저 골랐다"
NOTE_FEWER = "계산할 수 있는 날이 요청한 날 수보다 적어 있는 만큼만 냈다"
NOTE_SUM = "여러 설비의 날짜별 값은 설비 합계다"
NOTE_INCOMPLETE = "그날 데이터 기간 안 설비 중 발전량이 빠진 설비가 있는 날은 합계를 비교할 수 없어 순위에서 뺐다"
NOTE_BLANK = "항목 값이 비어 있는 날은 영으로 채우지 않고 순위에서 뺐다"
NOTE_NO_ROW = "제공 자료에 행이 없는 날은 순위에서 뺐다"


def run(call: ToolCall, frames: Frames) -> ToolResult:
    metric = m.METRICS[call.args["metric"]]
    condition = condition_from(call.args)
    judged = condition_days(frames, condition, call.window) if condition else None
    daily = daily_values(call, frames, metric, judged.matched if judged else None)
    top = call.args["order"] == m.ORDERS[0]
    count = call.args["n"]
    ordered = sorted(daily.values.items(), key=lambda item: (-item[1] if top else item[1], item[0]))
    chosen = ordered[:count]
    boundary = [value for _, value in ordered[: count + 1]]  # 컷 바로 다음 값까지 봐야 경계 동률을 안다
    tie = len(set(boundary)) < len(boundary)
    values = tuple(_row(daily, day, value, rank) for rank, (day, value) in enumerate(chosen, 1))

    selection = call.selection if metric.per_facility else None
    members = call.members if selection else None  # 날짜 값 항목(기상·SMP)은 설비 구성원과 무관하다
    usage = _usage(call, metric, condition, daily, judged, {day for day, _ in chosen})
    evidence = (
        *daily.evidence,
        *((condition_evidence(frames, condition, call.window, judged),) if condition and judged else ()),
    )
    notes = [
        *_metric_notes(metric, daily, len(call.members.included) if call.members else 0, judged),
        *((NOTE_CONDITION_MISSING,) if judged and judged.missing else ()),
        *((NOTE_NO_MATCH,) if judged and not judged.matched else ()),
        *((NOTE_FEWER,) if chosen and len(daily.values) < count else ()),
        *((NOTE_TIE,) if tie else ()),
        *facility_notes(usage),
    ]
    if not chosen:
        return ToolResult(SPEC.name, (), evidence, usage, "none", members, tuple(notes))
    # 조건 값이 없어 뺀 날도 순위에 들 수 있었던 날이므로 뺀 날이 하나라도 있으면 partial
    partial = bool(usage.excluded_days) or (facility_coverage(call, True) == "partial" if selection else call.clipped)
    return ToolResult(SPEC.name, values, evidence, usage, "partial" if partial else "full", members, tuple(notes))


def _usage(
    call: ToolCall,
    metric: m.Metric,
    condition: Condition | None,
    daily: DailyValues,
    judged: ConditionDays | None,
    shown: set[str],
) -> Usage:
    """판정 재료. 발전량 영·단위 보정 행·기여 설비는 돌려준 날(`shown`)의 01 행 기준이다."""
    rows = [row for row in daily.rows if row[COL_DATE] in shown]
    selection = call.selection if metric.per_facility else None
    included = call.members.included if call.members else ()
    efficiency = metric.name in EFFICIENCY
    cond = condition.metric if condition else None
    span = call.window or call.period
    return Usage(
        facilities=selection.facility_ids if selection else (),
        start=span.start if span else None,
        end=span.end if span else None,
        metrics=(metric.name, *((cond.name,) if cond else ())),
        weather_requested=metric.source == m.WEATHER or efficiency or bool(cond and cond.source == m.WEATHER),
        irradiance_requested=m.uses_irradiance(metric) or efficiency or bool(cond and m.uses_irradiance(cond)),
        zero_days=sum(1 for row in rows if number(row, COL_GENERATION) == 0),
        missing_days=daily.missing_days,
        unit_corrected_rows=sum(1 for row in rows if str(row.get(COL_UNIT_FLAG, "")).strip().startswith("Y")),
        clipped=call.clipped,
        install_type_used=selection.install_type_used if selection else False,
        excluded_days=(*daily.excluded, *(judged.excluded if judged else ())),
        used_facilities=used_facility_ids(included, rows) if metric.per_facility else (),
    )


def _row(daily: DailyValues, day: str, value: float, rank: int) -> ValueRow:
    current = date.fromisoformat(day)
    return ValueRow(day, value, daily.unit, daily.formula, None, current, current, rank, 1)


def _metric_notes(
    metric: m.Metric, daily: DailyValues, facility_count: int, judged: ConditionDays | None
) -> tuple[str, ...]:
    """항목별 안내 문장. 뺀 날이 있을 때만 그 사유 문장을 붙인다."""
    reasons = {e.reason for e in daily.excluded}
    if metric.name in EFFICIENCY:
        per_capacity = metric.name == m.EFFICIENCY_METRICS[1].name
        return (
            *(
                (NOTE_EXCLUDED_PER_CAPACITY if per_capacity else NOTE_EXCLUDED,)
                if reasons & EFFICIENCY_EXCLUDED
                else ()
            ),
            *((NOTE_GROUP,) if facility_count > 1 else ()),
        )
    if metric is UTILIZATION:
        return (NOTE_SIMPLE, *((NOTE_UTIL_BLANK,) if "metric_missing" in reasons else ()))
    if metric is GENERATION or metric is SETTLEMENT:
        return (
            *((NOTE_ESTIMATE,) if metric is SETTLEMENT else ()),
            *((NOTE_SUM,) if facility_count > 1 else ()),
            *((NOTE_INCOMPLETE,) if "generation_missing" in reasons else ()),
            *((NOTE_SMP_MISSING,) if "smp_missing" in reasons else ()),
        )
    return (
        *((NOTE_BLANK,) if "metric_missing" in reasons else ()),
        *((NOTE_NO_ROW,) if "no_row" in reasons else ()),
        *_sparse_notes(metric, daily, judged),
    )


def _sparse_notes(metric: m.Metric, daily: DailyValues, judged: ConditionDays | None) -> tuple[str, ...]:
    """적설 안내. 조건이 있으면 "기록 없음"은 조건을 만족한 날에 한정한다(요청 기간 전체로 말하지 않는다)."""
    if judged is None or daily.values:
        return sparse_notes(metric, daily.evidence[0].row_count > 0, empty=not daily.values)
    if metric.sparse and judged.matched:
        return (f"조건을 만족한 날에는 {metric.name} 기록이 없다(빈 날을 영으로 채우지 않았다)",)
    return ()  # 만족한 날이 없거나 조건을 판단하지 못한 날은 조건 안내 문장이 설명한다


TOOL = Tool(SPEC, run)
