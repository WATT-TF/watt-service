"""예비 경로 계획기: 규칙 해석 결과(`QueryPlan`) → 도구 호출 계획(`Plan(source="rules")`).

LLM이 유효한 계획을 못 낼 때만 흐름(`pipeline`)이 문항당 1회 부른다(DEC-20261027-03 "예비 경로 발동 조건").
숫자를 계산하지 않는다. 규칙 해석기가 읽은 지표·연산·묶음·설비·기간을 registry 도구 인자로 옮길 뿐이다.

- 지표 → 도구는 `BUILDERS` 표 한 곳(지표 하나 = 함수 하나). 묶음은 `_grouped` 한 곳:
  월별·`trend`·계절 → `get_monthly_series`(계절 경계는 만들지 않는다), 일별 → 하루면 그날 값, 31일 이하면 `get_daily_ranking`.
- 옮길 도구가 없는 묶음(주별, 31일 넘는 일별)과 기간을 못 읽은 질문은 빈 계획을 낸다 —
  흐름이 빈 계획을 차단한다(종료 코드 6 또는 8). 추측으로 인자를 채우지 않는다.
- 데이터 범위 밖(`out_of_scope`)은 `refuse` 호출 하나다. 기간이 지원 기간과 겹치지 않으면 `period_out_of_range`.
- 지표 이름·SMP 종류는 도구 enum(`watt_data.query.metrics`)에 있는 값만 쓴다. 없으면 import 때 실패한다.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date
from typing import Any

from watt_data.query import metrics as m
from watt_data.query.frames import Frames
from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START

from ..hints import build_aliases, compact, outside
from .base import Plan, PlannedCall, ToolFeedback
from .rules import QueryPlan, QueryPlanner

GENERATION, UTILIZATION, SETTLEMENT, SMP = "발전량", "이용률", "추정정산액", "SMP"
SMP_KIND = "주간평균"  # 정산 추정·다른 도구의 SMP 지표와 같은 열(이전 규칙 경로의 주간 SMP 평균과 같다)
# 질문에 다른 SMP 종류 이름(도구 enum)이 나오면 규칙 해석기는 종류를 고르지 못하므로 주간평균으로 대신 답하지 않는다
OTHER_SMP_KINDS = tuple(kind for kind in m.SMP_KINDS if kind != SMP_KIND)
# 규칙 해석기의 기상 지표 → (get_weather metric, 기본 집계). 평균을 물으면 mean
WEATHER = {
    "irradiance": ("일사량", "sum"),
    "sunshine": ("일조시간", "sum"),
    "precipitation": ("강수량", "sum"),
    "temperature": ("평균기온", "mean"),
}
GENERAL_WEATHER = ("irradiance", "precipitation", "temperature")  # 막연한 "기상" 질문에 조회할 항목
MAX_DAILY = 31  # get_daily_ranking n 상한(도구 선언)
_UNKNOWN = {GENERATION, UTILIZATION, SETTLEMENT, SMP, *(name for name, _ in WEATHER.values())} - set(m.METRICS)
if _UNKNOWN or SMP_KIND not in m.SMP_KINDS:
    raise RuntimeError(f"도구 enum에 없는 지표·종류: {sorted(_UNKNOWN)}")

Args = dict[str, Any]
Builder = Callable[[QueryPlan], tuple[PlannedCall, ...]]


def _period(plan: QueryPlan) -> Args:
    return {"start_date": plan.date_start, "end_date": plan.date_end}


def _facilities(plan: QueryPlan) -> Args:
    """본부 이름 + 지명 설비. 못 읽었으면 생략(= 전체 설비). 설비 하나로 순위를 물으면 전체 설비 안의 순위다."""
    chosen = [*plan.groups, *plan.facility_ids]
    if not chosen or (plan.operation == "rank" and not plan.groups and len(plan.facility_ids) == 1):
        return {}
    return {"facility_ids": chosen}


def _grouping(plan: QueryPlan) -> str | None:
    """도구로 옮길 묶음. 계절은 경계가 데이터 계약에 없어 경계를 만들지 않고 월별 값으로 답한다.
    하루 기간의 일별 묶음은 그날 값 하나다. 묶음 없는 `operation=trend`는 월별이다."""
    grouping = plan.grouping
    if grouping == "season" or (grouping is None and plan.operation == "trend"):
        return "month"
    if grouping == "day" and _days(plan) == 1:
        return None
    return grouping


def _days(plan: QueryPlan) -> int:
    return (date.fromisoformat(plan.date_end) - date.fromisoformat(plan.date_start)).days + 1  # type: ignore[arg-type]


def _aggregation(plan: QueryPlan, default: str) -> str:
    return "mean" if plan.operation == "average" else default


def _grouped(plan: QueryPlan, metric: str, default: str, per_facility: bool) -> tuple[PlannedCall, ...] | None:
    """묶음 호출. None = 묶음 없음(도구별 기간 호출), () = 옮길 도구가 없는 묶음(주별 등).

    월별 = `get_monthly_series`. 일별(31일 이하) = `get_daily_ranking`으로 기간 안 모든 날의 값(n = 일수)."""
    grouping = _grouping(plan)
    extra = _facilities(plan) if per_facility else {}
    if grouping is None:
        return None
    if grouping == "month":
        args: Args = {"metric": metric, **_period(plan), "aggregation": _aggregation(plan, default)}
        return (PlannedCall("get_monthly_series", {**args, **extra}),)
    if grouping == "day" and _days(plan) <= MAX_DAILY:
        return (PlannedCall("get_daily_ranking", {"metric": metric, **_period(plan), **extra, "n": _days(plan)}),)
    return ()


def _facility_tool(tool: str, metric: str, default: str) -> Builder:
    def build(plan: QueryPlan) -> tuple[PlannedCall, ...]:
        grouped = _grouped(plan, metric, default, per_facility=True)
        return grouped if grouped is not None else (PlannedCall(tool, {**_period(plan), **_facilities(plan)}),)

    return build


def _smp(plan: QueryPlan) -> tuple[PlannedCall, ...]:
    """SMP 어휘의 "주간"은 07~18시(주간평균 열)라 규칙 해석기의 주별 묶음(week)을 묶음으로 보지 않는다."""
    if plan.grouping == "week":
        plan = replace(plan, grouping=None)
    grouped = _grouped(plan, SMP, "mean", per_facility=False)
    return grouped if grouped is not None else (PlannedCall("get_smp", {"kind": SMP_KIND, **_period(plan)}),)


def _weather(name: str, default: str) -> Builder:
    def build(plan: QueryPlan) -> tuple[PlannedCall, ...]:
        grouped = _grouped(plan, name, default, per_facility=False)
        if grouped is not None:
            return grouped
        args = {"metric": name, "aggregation": _aggregation(plan, default), **_period(plan)}
        return (PlannedCall("get_weather", args),)

    return build


def _general_weather(plan: QueryPlan) -> tuple[PlannedCall, ...]:
    """막연한 "기상·날씨": 대표 기상 항목(`GENERAL_WEATHER`)을 모두 조회한다. 설비를 지명했으면 그 설비 발전량도 함께."""
    calls = tuple(call for metric in GENERAL_WEATHER for call in BUILDERS[metric](plan))
    if plan.facility_ids and calls:
        calls += BUILDERS["generation"](plan)
    return calls


BUILDERS: dict[str, Builder] = {
    "generation": _facility_tool("get_generation", GENERATION, "sum"),
    "utilization": _facility_tool("get_capacity_factor", UTILIZATION, "mean"),
    "settlement_estimate": _facility_tool("get_settlement", SETTLEMENT, "sum"),
    "smp": _smp,
    **{metric: _weather(name, default) for metric, (name, default) in WEATHER.items()},
}
BUILDERS["weather"] = _general_weather  # 다른 지표 builder를 쓰므로 표를 만든 뒤 등록
# 규칙 해석기 지표 → 도구 enum 이름(재계획 안내 문구용. 내부 이름을 LLM에 보이지 않는다)
METRIC_LABELS: dict[str, str] = {
    "generation": GENERATION,
    "utilization": UTILIZATION,
    "settlement_estimate": SETTLEMENT,
    "smp": SMP,
    **{metric: name for metric, (name, _) in WEATHER.items()},
    "weather": "·".join(WEATHER[m][0] for m in GENERAL_WEATHER),
}
# 설비를 못 읽어도 전체 설비로 답하는 지표(규칙 해석기의 missing_facility는 막지 않는다)
_ALL_FACILITY_OK = frozenset({"generation", "utilization", "settlement_estimate"})


def refuse_call(plan: QueryPlan) -> PlannedCall:
    start, end = plan.date_start, plan.date_end
    dated = start is not None and end is not None
    off = dated and outside(date.fromisoformat(start), date.fromisoformat(end), SUPPORTED_START, SUPPORTED_END)  # type: ignore[arg-type]
    return PlannedCall("refuse", {"reason": "period_out_of_range" if off else "item_not_in_data"})


def to_calls(plan: QueryPlan) -> tuple[PlannedCall, ...]:
    """규칙 해석 결과 하나 → 도구 호출(없으면 빈 값). 질문의 지표마다 호출을 만들고 같은 호출은 합친다."""
    if plan.status == "out_of_scope":
        return (refuse_call(plan),)
    ready = plan.status == "ready" or (plan.reason == "missing_facility" and plan.metric in _ALL_FACILITY_OK)
    if not ready or not (plan.date_start and plan.date_end):
        return ()
    calls: dict[str, PlannedCall] = {}  # 같은 호출은 한 번만(예: 막연한 기상 + 일사량)
    for metric in plan.metrics or (plan.metric,):
        builder = BUILDERS.get(metric or "")
        for call in builder(replace(plan, metric=metric)) if builder else ():
            calls.setdefault(json.dumps([call.tool, dict(call.args)], ensure_ascii=False, sort_keys=True), call)
    return tuple(calls.values())


class RulesPlanner:
    """`Planner` 구현(예비 경로). 재계획 피드백은 쓰지 않는다 — 규칙 해석은 같은 질문에 같은 계획을 낸다."""

    def __init__(self, interpreter: QueryPlanner) -> None:
        self._interpreter = interpreter

    @classmethod
    def from_frames(cls, frames: Frames) -> RulesPlanner:
        return cls(QueryPlanner.from_table(build_aliases(frames.master)))

    def plan(self, question: str, feedback: Sequence[ToolFeedback] = ()) -> Plan:
        parsed = self._interpreter.plan(question)
        if parsed.metric == "smp" and _names_other_smp_kind(question):
            return Plan((), "rules")
        return Plan(to_calls(parsed), "rules")


def _names_other_smp_kind(question: str) -> bool:
    text = compact(question)
    return any(compact(kind) in text for kind in OTHER_SMP_KINDS)
