"""흐름 제어: 계획 → 실행 → (도구 오류면 재계획) → 판정 → 조립 → 요약 → 검증.

- 계획은 최대 `MAX_PLANS`번(첫 계획 + 도구 오류 재계획 1회, DEC-20261031-01 결정 4). 도구 오류가 남으면 status를 낼 수 없어
  (판정기 계약 v2.2) `PipelineError("tool_error")`로 끝낸다. 오류를 지우고 일부만 답하지 않는다(L5).
- 조립한 답이 검증(06 스키마·source_ref·요약 숫자 추적·caveat 일관성)을 못 넘으면 재계획 없이 차단한다. 계획 문제가 아니고
  답을 코드가 조립해 다시 계획해도 같은 실패가 나기 때문이다(DEC-20261027-03 예비 경로 발동 조건, 과제 불변 규칙 1·3).
- 인자 검증(`check`, 예: `planning.arg_check.HintCheck`)은 재계획 기회가 남은 LLM 계획에만 적용한다. 지적된 호출은
  실행하지 않고 도구 오류처럼 재계획에 넘긴다. 마지막 계획은 검증하지 않는다 — 힌트가 틀릴 수 있어 지적만으로 차단하지 않는다.
- `validation`은 실측이다. `meta.retry_count`는 06 출력 스키마 재시도 수라 0이고, 계획 재시도 수는 `PipelineRun`에 남긴다(L4).
파일·로그 입출력은 하지 않는다(`cli`·`runlog` 몫).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from watt_contracts import schema_errors
from watt_data.query import registry
from watt_data.query.common import ToolError
from watt_data.query.frames import Frames
from watt_data.query.judgement import Judgement, judge

from .answers import validate_answer
from .assembly import assemble
from .execution import ExecutedCall, Runner, execute, feedback
from .planning import Plan, Planner, ToolFeedback
from .summary import summarize
from .validation_context import build_context

MAX_PLANS = 2
PlanCheck = Callable[[str, Plan, Frames], Mapping[int, ToolError]]


class PipelineError(Exception):
    """답을 만들지 못함. `code`: tool_error · no_calls · schema_invalid · not_traceable · caveats_invalid."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Attempt:
    plan: Plan
    executed: tuple[ExecutedCall, ...]


@dataclass(frozen=True)
class PipelineRun:
    answer: dict[str, Any]
    attempts: tuple[Attempt, ...]
    judgement: Judgement

    @property
    def replans(self) -> int:
        return len(self.attempts) - 1


def run(
    query_id: str,
    question: str,
    planner: Planner,
    frames: Frames,
    *,
    runner: Runner = registry.call,
    check: PlanCheck | None = None,
    clock: Callable[[], float] = time.perf_counter,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> PipelineRun:
    started, generated_at = clock(), now()
    attempts = _plan_and_execute(question, planner, frames, runner, check)
    final = attempts[-1]
    judgement = judge([item.record() for item in final.executed], frames)
    if judgement.status is None:
        code = "tool_error" if judgement.tool_errors else "no_calls"
        raise PipelineError(code, f"계획 {len(attempts)}회 뒤에도 status를 정할 수 없다({code})")
    answer = _build(query_id, question, final.plan, final.executed, judgement, frames, generated_at)
    answer["meta"]["latency_ms"] = max(0, int((clock() - started) * 1000))
    _validate(answer, final.plan, judgement, frames)
    return PipelineRun(answer, attempts, judgement)


def _plan_and_execute(
    question: str, planner: Planner, frames: Frames, runner: Runner, check: PlanCheck | None
) -> tuple[Attempt, ...]:
    attempts: list[Attempt] = []
    hints: tuple[ToolFeedback, ...] = ()
    for number in range(MAX_PLANS):
        plan = planner.plan(question, hints)
        if not plan.calls:
            raise PipelineError("no_calls", "계획에 도구 호출이 없다")
        can_replan = number < MAX_PLANS - 1
        rejected = check(question, plan, frames) if check and plan.source == "llm" and can_replan else {}
        executed = execute(plan, frames, runner, rejected)
        attempts.append(Attempt(plan, executed))
        hints = feedback(executed)
        if not hints:
            break
    return tuple(attempts)


def _build(
    query_id: str,
    question: str,
    plan: Plan,
    executed: tuple[ExecutedCall, ...],
    judgement: Judgement,
    frames: Frames,
    generated_at: datetime,
) -> dict[str, Any]:
    assembled = assemble(executed, judgement, frames)
    return {
        "query_id": query_id,
        "question": question,
        "status": assembled.status,
        "answer_summary": summarize(assembled.status, assembled.caveats),
        "figures": list(assembled.figures),
        "evidence": list(assembled.evidence),
        "data_caveats": list(assembled.caveats),
        "interpretation": None,
        "chart": None,
        "meta": {
            "model": plan.model,
            "prompt_version": plan.prompt_version,
            "generated_at": generated_at.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "latency_ms": 0,
            "retry_count": 0,
        },
        "validation": {"schema_ok": False, "figures_traceable": False, "caveats_applied": False, "rule_errors": []},
    }


def _validate(answer: dict[str, Any], plan: Plan, judgement: Judgement, frames: Frames) -> None:
    """검증 결과를 `answer["validation"]`에 실측으로 쓰고, 출력할 수 없으면 `PipelineError`로 차단한다."""
    context = build_context(answer, plan.calls, frames)
    checks = validate_answer(answer, context, judgement.caveats)
    schema = schema_errors(answer)
    answer["validation"] = {
        "schema_ok": not schema,
        "figures_traceable": checks["figures_traceable"],
        "caveats_applied": checks["caveats_applied"],
        "rule_errors": checks["rule_errors"],
    }
    if schema:
        raise PipelineError("schema_invalid", "; ".join(schema))
    if not checks["figures_traceable"]:
        raise PipelineError("not_traceable", "; ".join(checks["rule_errors"]) or "source_ref 또는 요약 숫자 추적 실패")
    if not checks["caveats_applied"]:
        raise PipelineError("caveats_invalid", "; ".join(checks["rule_errors"]))
