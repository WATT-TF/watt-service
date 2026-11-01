"""흐름 제어: 계획 → 실행 → 판정 → 조립 → 요약 → 검증. 도구 오류나 검증 실패는 재계획한다.

- 재계획은 최대 `MAX_RETRIES`(2)회, 계획은 `MAX_PLANS`번(DEC-20261028-04 보완 2, 재시도 최대 2회 후 차단).
  도구 오류가 남으면 status를 낼 수 없어(판정기 계약 v2.2) 오류를 지우고 일부만 답하지 않는다(L5).
- 조립한 답이 검증(06 스키마·source_ref·요약 숫자 추적·caveat 일관성)을 못 넘으면 그 사유를 재계획 힌트로 넘긴다.
  마지막 시도까지 실패하면 `PipelineError`로 끝내고 답을 출력하지 않는다(과제 불변 규칙 1·3).
- `validation`은 실측이다. `meta.retry_count`는 검증 실패로 다시 계획한 횟수(06 출력 재시도 수),
  도구 오류 재계획 수까지 합친 계획 재시도 수는 `PipelineRun.replans`에 남긴다(L4).
파일·로그 입출력은 하지 않는다(`cli`·`runlog` 몫).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from watt_contracts import schema_errors
from watt_data.query import registry
from watt_data.query.frames import Frames
from watt_data.query.judgement import Judgement, judge

from .answers import validate_answer
from .assembly import assemble
from .execution import ExecutedCall, Runner, execute, feedback
from .planning import Plan, Planner, ToolFeedback
from .summary import summarize
from .validation_context import build_context

MAX_RETRIES = 2
MAX_PLANS = 1 + MAX_RETRIES
VALIDATION_TOOL = "answer_validation"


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
    clock: Callable[[], float] = time.perf_counter,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> PipelineRun:
    started, generated_at = clock(), now()
    attempts: list[Attempt] = []
    hints: tuple[ToolFeedback, ...] = ()
    validation_retries = 0
    failure: PipelineError | None = None
    for _ in range(MAX_PLANS):
        plan = planner.plan(question, hints)
        if not plan.calls:
            raise PipelineError("no_calls", "계획에 도구 호출이 없다")
        executed = execute(plan, frames, runner)
        attempts.append(Attempt(plan, executed))
        hints = feedback(executed)
        if hints:
            failure = PipelineError("tool_error", f"계획 {len(attempts)}회 뒤에도 도구 오류가 남았다")
            continue
        judgement = judge([item.record() for item in executed], frames)
        if judgement.status is None:
            raise PipelineError("no_calls", "판정할 호출이 없다")
        answer = _build(query_id, question, plan, executed, judgement, frames, generated_at, validation_retries)
        failure = _validate(answer, plan, judgement, frames)
        if failure is None:
            answer["meta"]["latency_ms"] = max(0, int((clock() - started) * 1000))
            return PipelineRun(answer, tuple(attempts), judgement)
        hints = (ToolFeedback(0, VALIDATION_TOOL, {"error": failure.code, "message": str(failure)}),)
        validation_retries += 1
    assert failure is not None
    raise failure


def _build(
    query_id: str,
    question: str,
    plan: Plan,
    executed: tuple[ExecutedCall, ...],
    judgement: Judgement,
    frames: Frames,
    generated_at: datetime,
    retries: int,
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
            "retry_count": retries,
        },
        "validation": {"schema_ok": False, "figures_traceable": False, "caveats_applied": False, "rule_errors": []},
    }


def _validate(answer: dict[str, Any], plan: Plan, judgement: Judgement, frames: Frames) -> PipelineError | None:
    """검증 결과를 `answer["validation"]`에 실측으로 쓰고, 출력할 수 없으면 사유를 돌려준다."""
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
        return PipelineError("schema_invalid", "; ".join(schema))
    if not checks["figures_traceable"]:
        return PipelineError("not_traceable", "; ".join(checks["rule_errors"]) or "source_ref 또는 요약 숫자 추적 실패")
    if not checks["caveats_applied"]:
        return PipelineError("caveats_invalid", "; ".join(checks["rule_errors"]))
    return None
