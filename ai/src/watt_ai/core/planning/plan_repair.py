"""LLM 계획 바로잡기: 질문에서 코드로 확실히 읽히는 것과 어긋난 호출을 실행 전에 고친다. 값을 계산하지 않는다.

모델마다 틀리는 곳이 달라 재계획으로 맡기면 결과가 흔들린다. 인자 검증(`arg_check`)이 지적만 하는 것과 달리 여기서는 바로 고친다.
**확실할 때만 고치고, 아니면 그대로 둔다**: 맞는 계획을 다른 지표·기간·범위로 바꾸면 틀린 값이 answered로 나가기 때문이다.
규칙 하나 = 함수 하나이고 `RULES` 순서대로 적용한다. 질문 전체나 문항 ID로 가르지 않고 일반 어휘만 본다.

    drop_facility_list   값 호출이 있으면 설비 목록 조회를 뺀다
    rank_condition       "<조건> <숫자> 이상…인 날 중 <지표> 상위·하위 N일"인데 그 조건의 순위 호출이 없다 → 그 순위 호출(`repair_rank`)
    rank_unasked        날을 고르는 어휘가 전혀 없는데 일별 순위를 불렀다 → 같은 지표의 월별 호출
    rank_by_condition    순위 호출의 조건에 기준값이 없고 질문도 기준값을 말하지 않았다 → 조건 지표로 날을 고르는 순위
    rank_subject         "X 상위·하위"의 X(대표 지표)와 순위의 대표 지표가 다르다 → X의 순위. 세부 항목·kWh/MJ 지표는 바꾸지 않는다
    rank_extreme         그날 값을 묻는데 순위 없이 SMP·기상 기간 호출 하나만 있다 → 1일 순위(`repair_rank`)
    rank_both            "상위 N"과 "하위 N"을 함께 묻는데 한 방향만 불렀다 → 반대 방향 순위(`repair_rank`)
    rank_order           조건 없는 순위의 방향이 질문의 방향 어휘(하위·낮은… / 상위·높은…)와 반대다 → 질문 방향(`repair_rank`)
    rank_scope           기상·SMP 순위에 설비 인자가 있다 → 뺀다. 후속 호출이 그 범위를 이어받지 않게(`repair_rank`)
    named_months         질문이 나열한 달을 한 호출이 두 달 이상 합쳤다 → 달마다 호출. 범위·제외·부분 기간이면 하지 않는다
    fill_named_months    같은 지표 호출 한 종류가 나열한 달 일부만 덮었다 → 빠진 달을 채운다
    fit_scope            "N기"를 생략·초과했거나, 모든 설비 ID를 나열했거나, 전체를 묻는데 일부 ID만 넣었다 → 질문 범위
    fill_install_types   설치유형 둘 이상을 비교하는데 한 호출에 합쳤거나 한 유형만 불렀다 → 유형마다 호출(`repair_types`)
    add_missing_metrics  질문이 말한 지표의 호출이 없다 → 같은 기간으로 더한다. 설비 범위를 읽지 못하거나 설치유형·제외를 말하면 설비 지표는 더하지 않는다
    add_reason_weather   이유를 묻고 설비 실적·효율 두 기간을 비교한다 → 두 기간의 기상 비교 호출(`repair_reason`)
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from watt_data.query import registry
from watt_data.query.frames import Frames
from watt_data.query.metrics import EFFICIENCY_METRICS

from ..hints import FacilityAliases, FacilityScope, build_aliases, resolve_scope
from .base import Plan, PlannedCall
from .follow_rules import LINKED, UNSURE_SCOPE, period_call
from .metric_cover import question_metrics, uncalled_metrics
from .repair_months import PERIOD_TOOLS, Calls, _dedupe, _span, _with, _without, fill_named_months, named_months
from .repair_rank import rank_both, rank_condition, rank_extreme, rank_order, rank_scope
from .repair_reason import add_reason_weather
from .repair_types import fill_install_types
from .rules import GROUPINGS, METRICS, OPERATIONS
from .rules_plan import GENERATION, METRIC_LABELS, OTHER_SMP_KINDS, SETTLEMENT, SMP, UTILIZATION

REFUSE, RANKING, FACILITY_LIST = "refuse", "get_daily_ranking", "list_facilities"
MONTHLY, CONDITIONAL = "get_monthly_series", "get_conditional_summary"
FACILITY_TOOLS = frozenset({"get_generation", "get_capacity_factor", "get_settlement"})
FACILITY_METRICS = frozenset({GENERATION, UTILIZATION, SETTLEMENT})
EFFICIENCY = frozenset(m.name for m in EFFICIENCY_METRICS)
# 날을 고르는 질문의 어휘(하나라도 있으면 일별 순위를 그대로 둔다)
_RANK_WORDS = re.compile(
    "|".join(
        [
            dict(OPERATIONS)["rank"],
            dict(GROUPINGS)["day"],
            r"날(?!씨)",
            r"\d+\s*일",
            r"최대|최소|최댓값|최솟값|제일|1위|언제|때",
        ]
    )
)
# 기준을 말한 조건(숫자가 없어도 "평균 이상" 등): 조건을 지우지 않고 재계획에 맡긴다
_GIVEN_THRESHOLD = re.compile(r"이상|이하|넘는|넘은|넘을|미만|초과|보다\s*(?:높|낮|많|적|크|작)")
# 질문이 개별 설비·설치유형·설비별·제외를 말했다(전체 범위로 넓히지 않는다)
_NARROWER = re.compile(r"#\s*\d|수상|지상|건물|설비별|별로|각\s*설비|제외|빼고|말고|뺀|이외|나머지")
# 순위 지표를 바꿀 수 있는 대표 지표(세부 항목·kWh/MJ 지표는 덮어쓰지 않는다)
_CORE = ("generation", "utilization", "settlement_estimate", "smp", "irradiance", "precipitation")
_CORE_LABELS = frozenset(METRIC_LABELS[name] for name in _CORE)
_SUBJECTS = tuple(
    (METRIC_LABELS[name], re.compile(rf"(?:{pattern})\s*(?:상위|하위)", re.I))
    for name, pattern in METRICS
    if name in _CORE
)
_PARAMETERS = {
    d["function"]["name"]: frozenset(d["function"]["parameters"].get("properties", {})) for d in registry.declarations()
}


@dataclass(frozen=True)
class Context:
    text: str
    scope: FacilityScope
    all_ids: frozenset[str]
    type_members: Mapping[str, frozenset[str]] = field(default_factory=dict)

    @property
    def facilities(self) -> list[str] | None:
        """질문이 말한 설비 범위의 인자 값. 전체면 빈 목록, 읽지 못했으면 None."""
        if self.scope.everything:
            return []
        found = [*self.scope.groups, *self.scope.named]
        return found or None


Rule = Callable[[Context, Calls], Calls]


def _no_threshold(call: PlannedCall) -> bool:
    return call.tool == RANKING and call.args.get("threshold") is None


def drop_facility_list(ctx: Context, calls: Calls) -> Calls:
    kept = tuple(c for c in calls if c.tool != FACILITY_LIST)
    return kept or calls


def rank_unasked(ctx: Context, calls: Calls) -> Calls:
    if _RANK_WORDS.search(ctx.text):
        return calls
    return tuple(_monthly(c) if _no_threshold(c) and c.args.get("metric") not in EFFICIENCY else c for c in calls)


def _monthly(call: PlannedCall) -> PlannedCall:
    drop = {"order", "n", "condition_metric", "operator", "threshold"}
    return PlannedCall(MONTHLY, {k: v for k, v in call.args.items() if k not in drop})


def rank_by_condition(ctx: Context, calls: Calls) -> Calls:
    if _GIVEN_THRESHOLD.search(ctx.text):
        return calls
    return tuple(
        _without(_with(c, metric=c.args["condition_metric"]), "condition_metric", "operator", "threshold")
        if _no_threshold(c) and c.args.get("condition_metric") is not None
        else c
        for c in calls
    )


def rank_subject(ctx: Context, calls: Calls) -> Calls:
    subjects = [label for label, pattern in _SUBJECTS if pattern.search(ctx.text)]
    if len(subjects) != 1:
        return calls
    return tuple(
        _with(c, metric=subjects[0])
        if _no_threshold(c) and not c.args.get("condition_metric") and c.args.get("metric") in _CORE_LABELS
        else c
        for c in calls
    )


def _facility_metric(call: PlannedCall) -> bool:
    return call.tool in FACILITY_TOOLS or call.args.get("metric") in FACILITY_METRICS


def fit_scope(ctx: Context, calls: Calls) -> Calls:
    named = set(ctx.scope.named) if ctx.scope.counted and ctx.scope.whole else None
    result = []
    for call in calls:
        given = call.args.get("facility_ids")
        if "facility_ids" not in _PARAMETERS.get(call.tool, frozenset()) or not _facility_metric(call):
            result.append(call)
        elif named and (not given or set(given) > named):
            result.append(_with(call, facility_ids=list(ctx.scope.named)))
        elif given and (set(given) == ctx.all_ids or _whole_but_listed(ctx, given)):
            result.append(_without(call, "facility_ids"))
        else:
            result.append(call)
    return tuple(result)


def _whole_but_listed(ctx: Context, given: Any) -> bool:
    """전체를 묻는 질문인데 설비 ID 일부만 넣었다. 질문이 개별 설비·설치유형·설비별을 말하면 넓히지 않는다."""
    return ctx.scope.everything and not _NARROWER.search(ctx.text) and set(given) <= ctx.all_ids


def add_missing_metrics(ctx: Context, calls: Calls) -> Calls:
    if LINKED.search(ctx.text) or any(c.tool in {RANKING, CONDITIONAL} for c in calls):
        return calls
    sources = [c for c in calls if c.tool in PERIOD_TOOLS | {MONTHLY} and _span(c)]
    labels = uncalled_metrics(question_metrics(ctx.text), calls)
    if not sources or not labels:
        return calls
    added = [
        call
        for source in sources
        for label in labels
        for name in label.split("·")
        if (call := _same_period(ctx, source, name, sources))
    ]
    return _dedupe([*calls, *added])


def _same_period(ctx: Context, source: PlannedCall, label: str, sources: Sequence[PlannedCall]) -> PlannedCall | None:
    """확실할 때만 만든다: 설비 지표는 질문의 설비 범위를 읽었을 때, SMP는 다른 종류를 묻지 않았을 때, 하루 호출에는 더하지 않는다."""
    found = _span(source)
    if not found or found[0] == found[1]:
        return None
    if label == SMP and any(kind in ctx.text.replace(" ", "") for kind in OTHER_SMP_KINDS):
        return None
    span = {"start_date": source.args["start_date"], "end_date": source.args["end_date"]}
    scope: Mapping[str, Any] = {}
    if label in FACILITY_METRICS:
        if UNSURE_SCOPE.search(ctx.text):
            return None  # 설치유형·제외 범위는 코드가 읽지 못한다
        facilities = ctx.facilities
        if facilities is None and any(c.args.get("facility_ids") for c in sources):
            return None  # 질문에서 범위를 읽지 못했는데 앞 호출은 범위를 좁혔다
        scope = {"facility_ids": facilities} if facilities else {}
    if source.tool == MONTHLY:
        return PlannedCall(MONTHLY, {"metric": label, **span, **scope})
    call = period_call(span, label, scope)
    if call and call.tool == "get_weather" and re.search(rf"평균\s*{label}|{label}\s*평균", ctx.text):
        call = _with(call, aggregation="mean")
    return call


RULES: tuple[Rule, ...] = (
    drop_facility_list,
    rank_condition,
    rank_extreme,
    rank_unasked,
    rank_by_condition,
    rank_subject,
    rank_order,
    rank_both,
    rank_scope,
    named_months,
    fill_named_months,
    fit_scope,
    fill_install_types,
    add_missing_metrics,
    add_reason_weather,
)


@dataclass(frozen=True)
class PlanRepair:
    """흐름에 넣는 바로잡기. `refuse`가 든 계획과 규칙 계획은 그대로 둔다."""

    aliases: FacilityAliases
    all_ids: frozenset[str]
    type_members: Mapping[str, frozenset[str]] = field(default_factory=dict)

    @classmethod
    def from_frames(cls, frames: Frames) -> PlanRepair:
        facilities = frames.facilities
        return cls(
            build_aliases(frames.master),
            frozenset(f.facility_id for f in facilities),
            {
                t: frozenset(f.facility_id for f in facilities if f.install_type == t)
                for t in {f.install_type for f in facilities}
            },
        )

    def __call__(self, question: str, plan: Plan) -> Plan:
        if plan.source != "llm" or not plan.calls or any(c.tool == REFUSE for c in plan.calls):
            return plan
        text = unicodedata.normalize("NFKC", question)
        ctx = Context(text, resolve_scope(question, self.aliases), self.all_ids, self.type_members)
        calls = plan.calls
        for rule in RULES:
            calls = rule(ctx, calls)
        return replace(plan, calls=calls)
