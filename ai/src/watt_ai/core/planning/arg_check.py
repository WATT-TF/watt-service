"""LLM 계획 인자 검증: 결정론적 힌트(`core.hints`)와 계획 인자가 어긋나는 호출을 실행 전에 찾는다.

registry가 이미 막는 것(없는 도구·인자 스키마·날짜 형식·알 수 없는 설비)은 다시 보지 않는다. 여기서는 스키마로는 맞지만
질문과 어긋난 계획만 본다. 규칙 하나 = 함수 하나이고 `RULES`에 등록한다(분기문으로 규칙을 늘리지 않는다).

    facility_not_covered  질문에 나온 설비가 어느 설비 호출(펼친 뒤)에도 들어 있지 않다
    period_not_overlapping 질문에 날짜가 있는데 기간 호출이 하나도 그 기간과 겹치지 않는다
    facility_unresolved    설비 인자를 펼칠 수 없는데 질문에 본부·전체·"N기" 범위가 있다(그 범위를 쓰라고 안내)
    rank_condition_partial 순위 호출의 조건 인자가 일부만 있다(순위로 날을 고른 뒤 다른 항목을 구하는 순서를 안내)
    metric_not_called      질문이 말한 지표를 어느 호출도 다루지 않는다. 순위 호출이 있으면 후속 단계(`followup`)가 맡으므로 보지 않는다

계획이 `refuse`만이면 위 규칙 대신 `REFUSE_RULES`만 본다(DEC-20261101-02). `refuse`와 조회가 섞인 계획은 보지 않는다.

등록하지 않은 규칙(DEC-20261101-03 기각 — 실측에서 재계획만 늘고 정확도가 떨어졌다. 비교 실험용으로 `rules=`에 넘길 때만 쓴다):

    monthly_without_monthly_words  월별·추이·최고/최저 달 어휘가 없고 달을 둘 이상 말하지 않았는데 월별 도구를 썼다

    refuse_against_hints  질문 기간이 공통 지원 기간과 겹치고, 데이터 지표 어휘가 있고, 범위 밖 어휘가 없는데 `refuse`만 냈다

지적은 `ToolError("bad_arguments")`로 내고, 흐름이 그 호출을 실행하지 않고 도구 오류처럼 재계획 재료로 넘긴다.
**지적만으로 차단하지 않는다**: 힌트는 질문 일부만 읽으므로(상대 기간·별칭 누락) 틀릴 수 있다. 그래서 흐름은 재계획
기회가 남은 LLM 계획에만 검증을 적용한다(`pipeline`). 공개 질문 문구에 맞춘 예외는 두지 않는다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from watt_data.query import registry
from watt_data.query.common import ToolError
from watt_data.query.frames import Frames
from watt_data.query.selection import (
    SUPPORTED_END,
    SUPPORTED_START,
    FacilityInfo,
    Period,
    expand_facilities,
    parse_period,
)

from ..hints import (
    FacilityAliases,
    FacilityScope,
    PeriodHint,
    build_aliases,
    month_numbers,
    resolve_facilities,
    resolve_scope,
)
from ..hints import parse_period as parse_question_period
from .base import Plan, PlannedCall
from .metric_cover import uncalled_metrics
from .rules import GROUPINGS, METRICS, OPERATIONS
from .rules_plan import METRIC_LABELS
from .scope_vocab import out_of_scope

REFUSE = "refuse"
MONTHLY = "get_monthly_series"
RANKING = "get_daily_ranking"
_CONDITION_ARGS = ("condition_metric", "operator", "threshold")
PERIOD_TOOLS = ("get_generation", "get_capacity_factor", "get_settlement", "get_weather", "get_smp")
# 월별 값을 묻는 어휘: 규칙 해석기의 월·계절 묶음·추이 어휘 + 최고/최저 달을 묻는 표현
MONTHLY_WORDS = re.compile(
    "|".join(
        [pattern for name, pattern in (*GROUPINGS, *OPERATIONS) if name in {"month", "season", "trend"}]
        + [r"(?:최고|최저|가장)[^.?!]{0,12}(?:달|월)(?!\s*\d)", r"어느\s*달|몇\s*월|매월|매달|달마다"]
    )
)
# 도구 이름 → 선언된 인자 이름(선언은 registry 한 곳)
_PARAMETERS = {
    d["function"]["name"]: frozenset(d["function"]["parameters"].get("properties", {})) for d in registry.declarations()
}


@dataclass(frozen=True)
class QuestionHints:
    """질문에서 결정론적으로 읽은 설비 ID 후보와 기간."""

    facility_ids: tuple[str, ...]
    period: PeriodHint
    scope: FacilityScope = FacilityScope()  # 본부·전체 표현(재계획 안내에 쓴다)
    monthly_words: bool = False  # 월별 묶음·추이·계절·최고/최저 달 어휘가 있다
    months: frozenset[int] = frozenset()  # 질문에 나온 달 번호
    metrics: tuple[str, ...] = ()  # 규칙 해석기 지표 어휘표(`METRICS`)로 읽은 데이터 지표
    out_of_scope: bool = False  # 범위 밖 어휘(`scope_vocab.out_of_scope`)가 있다


Issues = dict[int, ToolError]
Rule = Callable[[QuestionHints, Sequence[PlannedCall], Sequence[FacilityInfo]], Issues]


def read_hints(question: str, aliases: FacilityAliases) -> QuestionHints:
    text = unicodedata.normalize("NFKC", question)
    return QuestionHints(
        resolve_facilities(question, aliases),
        parse_question_period(question),
        resolve_scope(question, aliases),
        bool(MONTHLY_WORDS.search(text)),
        month_numbers(text),
        tuple(name for name, pattern in METRICS if re.search(pattern, text, re.I)),
        out_of_scope(text),
    )


def _selection(call: PlannedCall, master: Sequence[FacilityInfo]) -> tuple[str, ...] | None:
    """설비 인자를 받는 호출이면 펼친 설비 ID(생략 = 전체), 아니면·펼칠 수 없으면 None."""
    if call.tool == REFUSE or not _accepts(call, "facility_ids"):
        return None
    selected = expand_facilities(call.args.get("facility_ids"), master)
    return None if isinstance(selected, ToolError) else selected.facility_ids


def _accepts(call: PlannedCall, name: str) -> bool:
    return name in _PARAMETERS.get(call.tool, frozenset())


def facility_not_covered(hints: QuestionHints, calls: Sequence[PlannedCall], master: Sequence[FacilityInfo]) -> Issues:
    scoped = [(i, s) for i, c in enumerate(calls) if (s := _selection(c, master)) is not None]
    if not hints.facility_ids or not scoped:
        return {}
    covered = set().union(*(set(s) for _, s in scoped))
    missing = [f for f in hints.facility_ids if f not in covered]
    if not missing:
        return {}
    names = {f.facility_id: f.name for f in master}
    shown = ", ".join(f"{f}({names.get(f, f)})" for f in missing)
    message = f"질문에 나온 설비 {shown}가 어느 호출의 facility_ids에도 없다. 설비 목록의 설비ID로 다시 고른다"
    return {scoped[0][0]: ToolError("bad_arguments", message, "facility_ids", tuple(missing))}


def _call_period(call: PlannedCall) -> Period | None:
    start, end = call.args.get("start_date"), call.args.get("end_date")
    if call.tool == REFUSE or not isinstance(start, str) or not isinstance(end, str):
        return None
    period = parse_period(start, end)
    return None if isinstance(period, ToolError) else period


def period_not_overlapping(
    hints: QuestionHints, calls: Sequence[PlannedCall], master: Sequence[FacilityInfo]
) -> Issues:
    asked = hints.period
    if asked.start is None or asked.end is None:
        return {}
    dated = [(i, p) for i, c in enumerate(calls) if (p := _call_period(c)) is not None]
    if not dated or any(_overlaps(p, asked.start, asked.end) for _, p in dated):
        return {}
    span = f"{asked.start.isoformat()}~{asked.end.isoformat()}"
    message = f"질문의 기간({span})과 겹치는 호출이 없다. start_date·end_date를 질문의 기간으로 다시 정한다"
    return {dated[0][0]: ToolError("bad_arguments", message, "start_date")}


def _overlaps(period: Period, start: date, end: date) -> bool:
    return not (period.end < start or period.start > end)


def facility_unresolved(hints: QuestionHints, calls: Sequence[PlannedCall], master: Sequence[FacilityInfo]) -> Issues:
    """설비 인자를 펼칠 수 없는데(없는 이름) 질문에서 본부·전체·"N기" 범위를 읽었으면 그 범위를 쓰라고 지적한다."""
    scope = hints.scope
    if not (scope.groups or scope.everything or scope.counted):
        return {}
    for index, call in enumerate(calls):
        given = call.args.get("facility_ids")
        if call.tool == REFUSE or not _accepts(call, "facility_ids") or not given:
            continue
        if isinstance(expand_facilities(given, master), ToolError):
            allowed = scope.named if scope.counted else scope.groups
            return {index: ToolError("bad_arguments", _scope_message(scope, master), "facility_ids", allowed)}
    return {}


def _scope_message(scope: FacilityScope, master: Sequence[FacilityInfo]) -> str:
    if scope.counted:
        return f"facility_ids에 없는 이름이 있다. 질문의 설비 수에 맞는 설비ID {', '.join(scope.named)}를 모두 쓴다"
    if scope.everything:
        return "facility_ids에 없는 이름이 있다. 질문은 모든 본부의 전체 설비를 가리키므로 facility_ids를 생략한다"
    shown = ", ".join(f"{g}({', '.join(f.facility_id for f in master if f.headquarters == g)})" for g in scope.groups)
    names = ", ".join(f"'{g}'" for g in scope.groups)
    return f"facility_ids에 없는 이름이 있다. 질문의 설비 범위는 {shown}이므로 facility_ids에 {names}를 그대로 쓴다"


def monthly_without_monthly_words(
    hints: QuestionHints, calls: Sequence[PlannedCall], master: Sequence[FacilityInfo]
) -> Issues:
    """월별 값을 묻지 않은 질문에 `get_monthly_series`를 쓰면 기간 도구로 다시 계획하라고 지적한다(재계획 1회, 차단 아님)."""
    if hints.monthly_words or len(hints.months) >= 2:
        return {}
    message = (
        "질문에 월별·추이·최고/최저 달을 묻는 어휘가 없다. 기간 전체 값(합계·평균)은 기간 도구"
        f"({', '.join(PERIOD_TOOLS)})로 다시 계획한다. 질문이 월별 값을 묻는 것이면 {MONTHLY}를 그대로 낸다"
    )
    return {i: ToolError("bad_arguments", message, "metric") for i, c in enumerate(calls) if c.tool == MONTHLY}


def rank_condition_partial(
    hints: QuestionHints, calls: Sequence[PlannedCall], master: Sequence[FacilityInfo]
) -> Issues:
    message = (
        "조건 인자는 condition_metric·operator·threshold를 모두 주거나 모두 뺀다. 기준값이 질문에 없고 어떤 항목의 "
        f"상위·하위 날을 고르는 것이면 조건 인자를 빼고 그 항목을 metric에 넣어 {RANKING}만 낸다. 다른 항목은 다음 단계에서 구한다"
    )
    return {
        i: ToolError("bad_arguments", message, "condition_metric")
        for i, c in enumerate(calls)
        if c.tool == RANKING and 0 < sum(c.args.get(a) is not None for a in _CONDITION_ARGS) < len(_CONDITION_ARGS)
    }


def metric_not_called(hints: QuestionHints, calls: Sequence[PlannedCall], master: Sequence[FacilityInfo]) -> Issues:
    if not calls or any(c.tool == RANKING for c in calls):
        return {}
    missing = uncalled_metrics(hints.metrics, calls)
    if not missing:
        return {}
    message = (
        f"질문에 나온 항목 {', '.join(missing)}을 다루는 호출이 없다. 앞 호출에 더해 그 항목의 호출도 같은 기간·설비로 낸다. "
        f"최고·최저인 날의 다른 값을 묻는 질문이면 날짜를 정하는 {RANKING}만 먼저 낸다"
    )
    return {0: ToolError("bad_arguments", message, "metric", missing)}


RULES: tuple[Rule, ...] = (
    facility_unresolved,
    facility_not_covered,
    period_not_overlapping,
    rank_condition_partial,
    metric_not_called,
)


def refuse_against_hints(hints: QuestionHints, calls: Sequence[PlannedCall], master: Sequence[FacilityInfo]) -> Issues:
    """거부만 낸 계획인데 힌트로는 거부할 이유가 보이지 않으면 모든 `refuse` 호출을 지적한다(재계획 1회, 차단 아님)."""
    asked = hints.period
    if asked.start is None or asked.end is None or not hints.metrics or hints.out_of_scope:
        return {}
    if asked.end < SUPPORTED_START or asked.start > SUPPORTED_END:
        return {}
    span = f"{asked.start.isoformat()}~{asked.end.isoformat()}"
    labels = ", ".join(dict.fromkeys(METRIC_LABELS.get(m, m) for m in hints.metrics))
    message = (
        f"질문 기간({span})은 제공 데이터 기간과 겹치고 질문에 제공 지표 어휘({labels})가 있다. "
        "그 지표를 묻는 부분은 조회 도구로, 제공 데이터에 없는 항목은 refuse로 함께 낸다. "
        "질문 전체가 제공 데이터에 없는 항목이면 refuse를 다시 낸다"
    )
    return {i: ToolError("bad_arguments", message, "reason") for i, c in enumerate(calls) if c.tool == REFUSE}


REFUSE_RULES: tuple[Rule, ...] = (refuse_against_hints,)


def check_calls(
    hints: QuestionHints,
    calls: Sequence[PlannedCall],
    master: Sequence[FacilityInfo],
    rules: Sequence[Rule] = RULES,
    refuse_rules: Sequence[Rule] = REFUSE_RULES,
) -> Issues:
    """호출 위치 → 지적. 앞 규칙의 지적이 남는다.

    `refuse`만인 계획은 `refuse_rules`만, `refuse`와 조회가 섞인 계획은 보지 않는다(DEC-20261027-03 #3, DEC-20261101-02).
    """
    if calls and all(c.tool == REFUSE for c in calls):
        rules = refuse_rules
    elif any(c.tool == REFUSE for c in calls):
        return {}
    issues: Issues = {}
    for rule in rules:
        for index, error in rule(hints, calls, master).items():
            issues.setdefault(index, error)
    return issues


class HintCheck:
    """흐름에 넣는 인자 검증(`PlanCheck`). 별칭표는 처음 부를 때 그 `Frames`의 00 마스터로 만든다."""

    def __init__(self, aliases: FacilityAliases | None = None, rules: Sequence[Rule] = RULES) -> None:
        self._aliases, self._rules = aliases, tuple(rules)

    def _table(self, frames: Frames) -> FacilityAliases:
        if self._aliases is None:
            self._aliases = build_aliases(frames.master)
        return self._aliases

    def __call__(self, question: str, plan: Plan, frames: Frames) -> Mapping[int, ToolError]:
        return check_calls(read_hints(question, self._table(frames)), plan.calls, frames.facilities, self._rules)
