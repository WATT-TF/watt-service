"""`get_daily_ranking` — 항목의 날짜별 값 상위·하위 N일(조건 선택).

하루 값은 `daily_values`가 정한다: 여러 설비의 발전량·추정정산액은 날짜별 합, 이용률은 날짜별 평균, 일사 대비 효율 지표
(kwh_per_mj 등)는 그날 설비 발전량 합 ÷ 그날 일사. 조건(`condition`)을 주면 조건을 만족한 날만 후보로 두고(조건 적용 → 값 계산 → 정렬) 조건 값이 없는 날은
판단할 수 없어 뺀다. 같은 값이면 날짜 오름차순이고 순위는 1부터 이어진다. 계산할 수 있는 날이 n보다 적으면 있는 만큼 낸다.

반환: 순위 행 하나가 하루다(라벨·기간 = 그 날짜, `observed_days` = 하루). `usage.metrics`는 [순위 항목, 조건 항목] 순이다.
발전량 영·단위 보정 행·기여 설비는 **돌려준 날**의 01 행 기준이다(답에 나가는 수치가 기댄 행).
근거는 후보 검토 범위다(조건이 있으면 조건 만족일의 행 + 조건 근거 두 줄). 후보 일수는 `usage.day_counts.candidate`에 있다.
여러 설비 발전량·추정정산액은 그날 행이 없는 설비가 있어도 있는 행만 더해 후보로 둔다(주최 측 회신 2026-10-29). 그런 날의
순위 행은 `missing_facilities`에 그 설비를 담는다(조건부 근거 합의 v0.5 2-1절).
"""

from __future__ import annotations

from datetime import date

from .. import metrics as m
from ..common import ToolResult, ValueRow
from ..condition import (
    NOTE_CONDITION_MISSING,
    NOTE_NO_MATCH,
    condition_days,
    condition_evidence,
    condition_from,
    day_selection,
)
from ..daily_values import DailyValues, daily_usage, daily_values
from ..day_counts import day_counts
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
from ..facility_days import facility_coverage, facility_notes
from ..frames import Frames
from .daily_notes import metric_notes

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

# notes는 숫자를 쓰지 않는다(요약에 옮겨져도 숫자 추적이 끊기지 않게). 일수·기간은 usage에 있다
NOTE_TIE = "같은 값인 날이 여럿이면 날짜가 이른 날을 먼저 골랐다"
NOTE_FEWER = "계산할 수 있는 날이 요청한 날 수보다 적어 있는 만큼만 냈다"


def run(call: ToolCall, frames: Frames) -> ToolResult:
    metric = m.METRICS[call.args["metric"]]
    condition = condition_from(call.args)
    judged = condition_days(frames, condition, call.window) if condition else None
    daily = daily_values(call, frames, metric, day_selection(condition, judged) if condition and judged else None)
    top = call.args["order"] == m.ORDERS[0]
    count = call.args["n"]
    ordered = sorted(daily.values.items(), key=lambda item: (-item[1] if top else item[1], item[0]))
    chosen = ordered[:count]
    boundary = [value for _, value in ordered[: count + 1]]  # 컷 바로 다음 값까지 봐야 경계 동률을 안다
    tie = len(set(boundary)) < len(boundary)
    values = tuple(_row(daily, day, value, rank) for rank, (day, value) in enumerate(chosen, 1))

    selection = call.selection if metric.per_facility else None
    members = call.members if selection else None  # 날짜 값 항목(기상·SMP)은 설비 구성원과 무관하다
    counts = day_counts(call.window, daily, condition, judged)
    usage = daily_usage(call, metric, condition, daily, judged, {day for day, _ in chosen}, counts)
    evidence = (
        *daily.evidence,
        *(condition_evidence(frames, condition, call.window, judged) if condition and judged else ()),
    )
    notes = [
        *metric_notes(metric, daily, len(call.members.included) if call.members else 0, judged),
        *((NOTE_CONDITION_MISSING,) if judged and judged.missing else ()),
        # 판단한 날이 없으면 "만족한 날이 없다"고 하지 않는다(결측 안내만)
        *((NOTE_NO_MATCH,) if judged and judged.judged and not judged.matched else ()),
        *((NOTE_FEWER,) if chosen and len(daily.values) < count else ()),
        *((NOTE_TIE,) if tie else ()),
        *facility_notes(usage),
    ]
    if not chosen:
        return ToolResult(SPEC.name, (), evidence, usage, "none", members, tuple(notes))
    # 조건 값이 없어 뺀 날도 순위에 들 수 있었던 날이므로 뺀 날이 하나라도 있으면 partial
    partial = bool(usage.excluded_days) or (facility_coverage(call, True) == "partial" if selection else call.clipped)
    return ToolResult(SPEC.name, values, evidence, usage, "partial" if partial else "full", members, tuple(notes))


def _row(daily: DailyValues, day: str, value: float, rank: int) -> ValueRow:
    """순위 행 하나 = 하루. 대상 근거(0번 줄)에 기대고, 그날 행이 없는 설비를 함께 넘긴다(요약 문장용)."""
    current = date.fromisoformat(day)
    missing = daily.missing_facilities.get(day, ())
    return ValueRow(day, value, daily.unit, daily.formula, None, current, current, rank, 1, missing_facilities=missing)


TOOL = Tool(SPEC, run)
