"""흐름 제어: 계획 → 실행 → (도구 오류면 재계획) → (필요하면 예비 경로) → 판정 → 조립 → 요약 → 검증.

- 주 계획기는 최대 `MAX_PLANS`번(첫 계획 + 도구 오류 재계획 1회, DEC-20261031-01 결정 4).
- 예비 경로(`fallback`, 규칙 해석기)는 문항당 1회, DEC-20261027-03 "예비 경로 발동 조건"대로만 쓴다.
  발동: 주 계획기가 계획을 못 냄(`PlanUnavailable`: connection·timeout·bad_response·empty_plan, 빈 계획 포함),
  재계획 1회 뒤에도 도구 오류(`tool_error`). `not_implemented` 도구 오류는 발동하지 않고 바로 차단한다.
  `refuse` 호출, 06 스키마·숫자 추적 실패는 계획 문제가 아니라 발동하지 않는다.
- 도구 오류 뒤 예비 경로: 규칙 계획이 오류 호출의 요청 부분을 전부 대신하지 않으면(`substitution`) 그 오류 호출을
  판정기 입력에 남긴다 → status None → `PipelineError("tool_error")`(종료 코드 6). 대체 관계는 `replacements`에 남긴다.
  답은 규칙 계획만으로 만든다(앞 LLM 계획의 성공 호출은 섞지 않는다 — 계획 출처 `rules` 하나).
  도구 오류가 남은 채 규칙 계획이 앞 시도들에서 실행한 호출을 잇지 못하면(`drops_request`) 그 요청이 사라지므로 차단한다.
- 재계획이 도구 오류 없이 끝나도 앞 시도의 오류 호출을 전부 대신하지 못하면 예비 경로로 간다(같은 대체 기준).
- 인자 검증 지적(`Attempt.rejected`)은 앞 단계 도구 오류로 세지 않는다(지적만으로 차단하지 않는다).
  지적한 `refuse` 뒤 재계획이 계획을 못 내면 규칙 예비 경로를 먼저 쓰고, 그 계획도 비면 지적한 `refuse`를 그대로 실행한다.
- 빈 규칙 계획: 앞 단계 도구 오류가 남아 있으면 `tool_error`(6), 실패한 호출이 없을 때만 `no_calls`(8).
- 도구 오류가 남으면 status를 낼 수 없다(판정기 계약 v2.2). 오류를 지우고 일부만 답하지 않는다(L5).
  예외는 결과 기반 후속 단계(`followup`) 하나다. 그 단계가 실패하면 1단계 결과로 `partial`을 낸다(DEC-20261031-01 결정 4).
- 최종 계획을 실행한 설비가 질문의 "N기" 설비를 다 덮지 못하면 일부 설비 합계를 답으로 내지 않고 차단한다(`scope_gap`).
- 조립한 답이 검증(06 스키마·source_ref·요약 숫자 추적·caveat 일관성)을 못 넘으면 재계획 없이 차단한다.
- 인자 검증(`check`)은 재계획 기회가 남은 LLM 계획에만 적용한다. 지적된 호출은 실행하지 않고 재계획에 넘긴다.
- 서술기(`composer`)가 있으면 템플릿 요약을 LLM이 다시 쓴다. 다시 쓴 답이 검증을 못 넘으면 템플릿으로 둔다(차단하지 않는다).
- `validation`은 실측이다. `meta.retry_count`는 06 출력 스키마 재시도 수라 0이고, 계획 재시도 수는 `PipelineRun`에 남긴다(L4).
- 처리 단계 시간(`stage_timing`: 도구·응답·검증)은 `Trace.timing`에 기록만 한다. 분기·답 JSON에는 쓰지 않는다.
파일·로그 입출력은 하지 않는다(`cli`·`runlog` 몫). 실패에도 시도 기록을 `PipelineError.trace`로 넘긴다.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

from watt_data.query import registry
from watt_data.query.common import ToolError, ToolResult
from watt_data.query.frames import Frames
from watt_data.query.judgement import FACILITIES, CallRecord, Judgement, judge

from .attempts import Attempt, Trace
from .block_reason import DROPPED_REQUEST, SCOPE_INCOMPLETE
from .composer import Composer, apply_narration, narrate
from .execution import ExecutedCall, Runner, execute, feedback
from .finalize import AnswerInvalid, build, passes, validate
from .followup import FollowUp, MissingMetrics, RuleFollow, follow_up
from .planning import Plan, Planner, ToolFeedback
from .planning.llm import PlanUnavailable
from .stage_timing import StageClock
from .substitution import drops_request, substitute

MAX_PLANS = 2
NOT_IMPLEMENTED = "not_implemented"
TIE_NOTE = "순위 경계값과 같은 날을 포함해 집계했다"
REFUSE = "refuse"
PlanFix = Callable[[str, Plan], Plan]
PlanCheck = Callable[[str, Plan, Frames], Mapping[int, ToolError]]
ScopeGap = Callable[[str, Sequence[Sequence[str]], Frames], tuple[str, ...]]


class PipelineError(Exception):
    """답을 만들지 못함. `code`: tool_error · no_calls · not_implemented · plan_unavailable ·
    schema_invalid · not_traceable · caveats_invalid · facility_scope_incomplete."""

    def __init__(
        self,
        code: str,
        message: str,
        trace: Trace | None = None,
        kind: str | None = None,
        rule_errors: tuple[str, ...] = (),
    ) -> None:
        super().__init__(message)
        self.code = code
        self.trace = trace or Trace()
        self.kind = kind  # 같은 code 안에서 사유를 가르는 값(`block_reason`)
        self.rule_errors = (
            rule_errors  # 검증 실패 사유 원문(설비 누락이면 빠진 설비 ID). `block_reason`이 코드 부분만 쓴다
        )


@dataclass(frozen=True)
class PipelineRun:
    answer: dict[str, Any]
    attempts: tuple[Attempt, ...]
    judgement: Judgement
    trace: Trace = field(default_factory=Trace)

    @property
    def replans(self) -> int:
        return self.trace.replans

    @property
    def fallback_reason(self) -> str | None:
        return self.trace.fallback_reason


def run(
    query_id: str,
    question: str,
    planner: Planner,
    frames: Frames,
    *,
    fallback: Planner | None = None,
    runner: Runner = registry.call,
    check: PlanCheck | None = None,
    scope_gap: ScopeGap | None = None,
    missing: MissingMetrics | None = None,
    rule_follow: RuleFollow | None = None,
    repair: PlanFix | None = None,
    composer: Composer | None = None,
    clock: Callable[[], float] = time.perf_counter,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> PipelineRun:
    started, generated_at = clock(), now()
    stages = StageClock(clock)  # 기록만 한다. 실패해도 도달한 단계 시간을 `PipelineError.trace`에 붙인다
    runner = stages.timed(runner)
    try:
        attempts: list[Attempt] = []
        reason = _plan_and_execute(question, planner, frames, runner, check, attempts, repair)
        trace = Trace(tuple(attempts))
        records: list[CallRecord]
        step = FollowUp()
        if reason is None:
            first = attempts[-1]
            step = follow_up(question, planner, first, frames, runner, MAX_PLANS - len(attempts), missing, rule_follow)
            attempts += step.attempts
            trace = Trace(tuple(attempts), follow_ups=len(step.attempts), follow_up_failed=step.failed)
            final = _with_follow_up(first, step)
            records = [item.record() for item in final.executed]
        else:
            final, records, trace = _fall_back(question, fallback, frames, runner, attempts, reason)
        with stages.stage("compose"):
            judgement = judge(records, frames)
            if step.failed and judgement.status == "answered":
                judgement = replace(judgement, status="partial")
            if judgement.status is None:
                code = "tool_error" if judgement.tool_errors else "no_calls"
                raise PipelineError(code, f"계획 {len(trace.attempts)}회 뒤에도 status를 정할 수 없다({code})", trace)
            missing = scope_gap(question, _used_facilities(final), frames) if scope_gap else ()
            if missing:
                raise PipelineError(
                    SCOPE_INCOMPLETE, f"질문의 설비 중 계산에서 빠짐: {', '.join(missing)}", trace, rule_errors=missing
                )
            clauses = (TIE_NOTE,) if step.tie else ()
            answer, parts = build(
                query_id, question, final.plan, final.executed, judgement, frames, generated_at, clauses
            )
            if composer is not None:
                narration = narrate(answer, parts, composer, lambda a: passes(a, final.plan, judgement, frames))
                trace = replace(trace, narration=apply_narration(answer, narration, composer))
        answer["meta"]["latency_ms"] = max(0, int((clock() - started) * 1000))
        try:
            with stages.stage("validate"):
                validate(answer, final.plan, judgement, frames)
        except AnswerInvalid as error:
            raise PipelineError(error.code, str(error), trace, rule_errors=error.rule_errors) from error
    except PipelineError as error:
        error.trace = replace(error.trace, timing=stages.to_dict())
        raise
    trace = replace(trace, timing=stages.to_dict())
    return PipelineRun(answer, trace.attempts, judgement, trace)


def _with_follow_up(first: Attempt, step: FollowUp) -> Attempt:
    """판정·조립에 넣을 시도: 1단계 호출 + 후속 호출(DEC-20261031-01 결정 4)."""
    if not step.executed:
        return first
    calls = first.plan.calls + tuple(item.call for item in step.executed)
    return Attempt(replace(first.plan, calls=calls), first.executed + step.executed)


def _used_facilities(attempt: Attempt) -> list[tuple[str, ...]]:
    """값을 계산한 호출마다 펼친 설비 ID. 기상·SMP처럼 설비 값이 아닌 호출은 비어 있고, 설비 목록 조회는 뺀다."""
    return [
        e.result.usage.facilities
        for e in attempt.executed
        if isinstance(e.result, ToolResult) and e.call.tool != FACILITIES
    ]


def _plan_and_execute(
    question: str,
    planner: Planner,
    frames: Frames,
    runner: Runner,
    check: PlanCheck | None,
    attempts: list[Attempt],
    repair: PlanFix | None = None,
) -> str | None:
    """주 계획기 단계. 예비 경로 발동 사유를 돌려준다(None = 발동 없음, 마지막 시도로 판정한다)."""
    hints: tuple[ToolFeedback, ...] = ()
    for number in range(MAX_PLANS):
        try:
            plan = repair(question, planner.plan(question, hints)) if repair else planner.plan(question, hints)
        except PlanUnavailable as unavailable:
            return unavailable.reason
        if not plan.calls:
            return "empty_plan"
        can_replan = number < MAX_PLANS - 1
        rejected = check(question, plan, frames) if check and plan.source == "llm" and can_replan else {}
        executed = execute(plan, frames, runner, rejected)
        attempts.append(Attempt(plan, executed, frozenset(rejected)))
        _stop_if_not_implemented(attempts)
        hints = feedback(executed)
        if not hints:
            return "tool_error" if _replan_left_errors(attempts, frames) else None
    return "tool_error"


def _open_errors(attempts: Sequence[Attempt]) -> tuple[tuple[int, ExecutedCall], ...]:
    """남은 도구 오류: 오류가 있는 마지막 시도의 호출들."""
    return next((a.tool_errors for a in reversed(attempts) if a.tool_errors), ())


def _replan_left_errors(attempts: Sequence[Attempt], frames: Frames) -> bool:
    """재계획이 도구 오류 없이 끝났어도 앞 시도의 오류 호출을 전부 대신하지 못했는지(D07 2절)."""
    if len(attempts) < 2:
        return False
    return not all(r.replaced for r in substitute(attempts[-2].tool_errors, attempts[-1].executed, frames.facilities))


def _fall_back(
    question: str,
    fallback: Planner | None,
    frames: Frames,
    runner: Runner,
    attempts: list[Attempt],
    reason: str,
) -> tuple[Attempt, list[CallRecord], Trace]:
    """예비 경로 1회. 판정기 입력 = 규칙 계획 호출 + 대신하지 못한 앞 단계 오류 호출."""
    failed = _open_errors(attempts)
    if fallback is None:
        restored = None if failed else _restore_refuse(frames, runner, attempts, reason)
        if restored:
            return restored
        trace = Trace(tuple(attempts))
        if failed:
            raise PipelineError("tool_error", "재계획 뒤에도 도구 오류가 남았고 예비 경로가 없다", trace)
        code = "no_calls" if reason == "empty_plan" else "plan_unavailable"
        raise PipelineError(code, f"계획을 낼 수 없다({reason})", trace)
    plan = fallback.plan(question)
    restored = None if plan.calls or failed else _restore_refuse(frames, runner, attempts, reason)
    if restored:
        return restored
    if not plan.calls:
        trace = Trace(tuple(attempts), reason)
        code = "tool_error" if failed else "no_calls"
        raise PipelineError(code, f"예비 경로 계획이 비었다(앞 단계 도구 오류 {len(failed)}건)", trace)
    earlier = [item for attempt in attempts for item in attempt.ran if all(item is not e for _, e in failed)]
    executed = execute(plan, frames, runner)
    attempts.append(Attempt(plan, executed))
    replacements = substitute(failed, executed, frames.facilities)
    trace = Trace(tuple(attempts), reason, replacements, fallback_planned=True)
    _stop_if_not_implemented(attempts, trace)
    if failed and drops_request(earlier, plan.calls, frames.facilities):
        raise PipelineError("tool_error", "예비 경로 계획이 앞 시도의 호출을 잇지 못한다", trace, DROPPED_REQUEST)
    left = {r.failed_index for r in replacements if not r.replaced}
    kept = [item.record() for i, item in failed if i in left]
    return attempts[-1], [item.record() for item in executed] + kept, trace


def _restore_refuse(
    frames: Frames, runner: Runner, attempts: list[Attempt], reason: str
) -> tuple[Attempt, list[CallRecord], Trace] | None:
    """인자 검증이 지적한 `refuse` 뒤 재계획이 계획을 못 냈을 때, 그 `refuse`를 그대로 실행한다(지적 전과 같은 refused).

    재계획에 실패하면 `attempts[-1]`이 지적받은 첫 계획이다. 규칙 예비 경로가 답을 내면 그쪽을 쓰고, 이 함수는
    규칙 계획이 비었거나 예비 경로가 없을 때만 쓴다 — 지적만으로 답 JSON 없이 끝나지 않게(DEC-20261101-02).
    """
    if not attempts:
        return None
    last = attempts[-1]
    calls = tuple(c for i, c in enumerate(last.plan.calls) if i in last.rejected and c.tool == REFUSE)
    if not calls:
        return None
    plan = Plan(calls, last.plan.source, last.plan.model, last.plan.prompt_version)
    executed = execute(plan, frames, runner)
    attempts.append(Attempt(plan, executed))
    trace = Trace(tuple(attempts), reason, fallback_planned=True)
    return attempts[-1], [item.record() for item in executed], trace


def _stop_if_not_implemented(attempts: list[Attempt], trace: Trace | None = None) -> None:
    """`not_implemented` 도구 오류는 재계획·예비 경로 없이 바로 차단한다(DEC-20261028-04 보완 2)."""
    for _, item in attempts[-1].errors:
        if isinstance(item.result, ToolError) and item.result.code == NOT_IMPLEMENTED:
            raise PipelineError(
                NOT_IMPLEMENTED, f"{item.call.tool}: 구현되지 않은 도구", trace or Trace(tuple(attempts))
            )
