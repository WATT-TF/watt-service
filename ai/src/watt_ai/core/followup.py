"""결과 기반 후속 계획(연쇄 호출) — DEC-20261031-01 결정 2~4.

1단계 `get_daily_ranking` 결과를 보고 한 번 더 계획한다. 값은 코드가 그대로 넘기고, LLM은 옮겨 적기만 한다.
- 후보: 1단계 계획이 LLM 계획이고 성공한 순위 호출이 있으며, 질문이 말한 지표 중 1단계가 다루지 않은 것이 있을 때.
  순위만 묻는 질문에 불필요한 호출·연결 실패가 생기지 않게 한다.
- 이어받은 호출은 전부 연결 검사(`check_link`)를 받는다. 순위 호출이 여럿이면 어느 하나와 이어지면 된다.
- 도구 오류·연결 실패는 남은 재계획 예산 안에서 다시 계획한다. 그래도 실패하면 `failed`를 돌려주고, 흐름이 1단계 결과로 `partial`을 낸다.
- 이어받은 호출의 설비는 순위 호출과 같아야 한다(순위가 설비 값일 때). 기상·SMP 순위는 설비가 없어 보지 않는다.
- 호출이 성공해도 질문이 말한 지표가 여전히 빠져 있으면 받은 값은 내되 `failed`로 돌려 `partial`을 낸다.
- 후속 계획이 비면 도구 오류는 아니지만 질문이 말한 지표가 빠진 채다. 차단하지 않고 `failed`로 돌려 `partial`을 낸다
  (2026-11-03 갱신, 결정 4의 "추가 호출 없음"을 바꿨다. 없는 답을 answered로 내지 않는다).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from watt_data.query.common import ToolError, ToolResult
from watt_data.query.frames import Frames
from watt_data.query.link_check import LinkCheck, check_link

from .attempts import Attempt
from .execution import ExecutedCall, Runner, execute, feedback
from .planning import FollowUpPlanner, Plan, RankedCall, RankRow, ToolFeedback
from .planning.llm import PlanUnavailable

RANKING = "get_daily_ranking"
MissingMetrics = Callable[[str, Plan], Sequence[str]]


@dataclass(frozen=True)
class FollowUp:
    """후속 단계 결과. `executed`: 판정·조립에 더할 호출(실패면 비움). `failed`: 실패 사유, 없으면 None."""

    attempts: tuple[Attempt, ...] = ()
    executed: tuple[ExecutedCall, ...] = ()
    failed: str | None = None
    tie: bool = False  # 경계값과 같은 날이 순위 밖에 있어 함께 집계했다


def follow_up(
    question: str,
    planner: object,
    first: Attempt,
    frames: Frames,
    runner: Runner,
    replans_left: int,
    missing: MissingMetrics | None,
) -> FollowUp:
    ranks = _ranks(first.executed)
    if not ranks or missing is None or first.plan.source != "llm" or not isinstance(planner, FollowUpPlanner):
        return FollowUp()
    if not missing(question, first.plan):
        return FollowUp()
    digest = tuple(_digest(item) for item in ranks)
    attempts: list[Attempt] = []
    hints: tuple[ToolFeedback, ...] = ()
    for _ in range(replans_left + 1):
        try:
            plan = planner.follow_up(question, digest, hints)
        except PlanUnavailable as unavailable:
            return FollowUp(tuple(attempts), failed=unavailable.reason)
        if not plan.calls:
            return FollowUp(tuple(attempts), failed="empty_plan")
        executed = execute(plan, frames, runner)
        attempts.append(Attempt(plan, executed))
        hints = feedback(executed)
        checks: list[LinkCheck] = []
        if not hints:
            checks = [_best_link(ranks, item) for item in executed]
            hints = _link_feedback(executed, checks)
            hints = hints or _scope_feedback(ranks, executed)
        if not hints:
            merged = replace(first.plan, calls=first.plan.calls + plan.calls)
            still = "metric_still_missing" if missing(question, merged) else None
            return FollowUp(tuple(attempts), executed, still, any(c.status == "tie" for c in checks))
    return FollowUp(tuple(attempts), failed="exhausted")


def _ranks(executed: Sequence[ExecutedCall]) -> list[ExecutedCall]:
    return [item for item in executed if item.call.tool == RANKING and isinstance(item.result, ToolResult)]


def _digest(item: ExecutedCall) -> RankedCall:
    assert isinstance(item.result, ToolResult)  # `_ranks`가 걸렀다
    rows = tuple(
        RankRow(row.period_start.isoformat(), row.value)
        for row in item.result.values
        if row.rank is not None and row.period_start is not None and row.value is not None
    )
    return RankedCall(dict(item.call.args), rows)


def _best_link(ranks: Sequence[ExecutedCall], item: ExecutedCall) -> LinkCheck:
    checks = [check_link(rank.record(), item.record()) for rank in ranks]
    return next((c for c in checks if c.status == "ok"), next((c for c in checks if c.status == "tie"), checks[0]))


def _facilities(item: ExecutedCall) -> frozenset[str]:
    return frozenset(item.result.usage.facilities) if isinstance(item.result, ToolResult) else frozenset()


def _scope_feedback(ranks: Sequence[ExecutedCall], executed: Sequence[ExecutedCall]) -> tuple[ToolFeedback, ...]:
    """순위가 설비 값이면 이어받은 호출도 그 순위들 중 하나와 설비가 같아야 한다."""
    scopes = {_facilities(rank) for rank in ranks}
    if frozenset() in scopes:
        return ()
    return tuple(
        ToolFeedback(i, item.call.tool, ToolError("bad_arguments", "순위 호출과 설비 범위가 다르다").to_dict())
        for i, item in enumerate(executed)
        if _facilities(item) not in scopes
    )


def _link_feedback(executed: Sequence[ExecutedCall], checks: Sequence[LinkCheck]) -> tuple[ToolFeedback, ...]:
    return tuple(
        ToolFeedback(
            index,
            item.call.tool,
            ToolError("bad_arguments", f"순위 결과를 그대로 이어받지 않았다({check.reason})").to_dict(),
        )
        for index, (item, check) in enumerate(zip(executed, checks, strict=True))
        if check.status == "mismatch"
    )
