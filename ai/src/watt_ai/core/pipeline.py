"""흐름 제어: 계획 → 실행 → (도구 오류면 재계획) → 판정 → 조립 → 요약 → 검증.

- 계획은 최대 `MAX_PLANS`번(첫 계획 + 재계획 1회, 검토 L6). 도구 오류가 남으면 status를 낼 수 없어(판정기 계약 v2.2)
  `PipelineError("tool_error")`로 끝낸다. 오류를 지우고 일부만 답하지 않는다(L5).
- 검증 결과는 실측으로 기록한다. 06 스키마 오류나 요약 숫자 추적 실패는 출력하지 않는다(과제 불변 규칙 1·3).
  caveat 규칙 검사는 검증기 task 갱신 전이라 결과만 `validation`에 남기고 출력을 막지 않는다.
- `meta.retry_count`는 06 출력 스키마 재시도 수다. 답 JSON은 코드가 조립하므로 0이고, 계획 재시도 수는 `PipelineRun`에 남긴다(L4).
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

MAX_PLANS = 2


class PipelineError(Exception):
    """답을 만들지 못함. `code`: tool_error · no_calls · schema_invalid · not_traceable."""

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
    attempts = _plan_and_execute(question, planner, frames, runner)
    final = attempts[-1]
    judgement = judge([item.record() for item in final.executed], frames)
    if judgement.status is None:
        code = "tool_error" if judgement.tool_errors else "no_calls"
        raise PipelineError(code, f"계획 {len(attempts)}회 뒤에도 status를 정할 수 없다({code})")
    assembled = assemble(final.executed, judgement, frames)
    answer: dict[str, Any] = {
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
            "model": final.plan.model,
            "prompt_version": final.plan.prompt_version,
            "generated_at": generated_at.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "latency_ms": 0,
            "retry_count": 0,
        },
        "validation": {"schema_ok": False, "figures_traceable": False, "caveats_applied": False, "rule_errors": []},
    }
    answer["meta"]["latency_ms"] = max(0, int((clock() - started) * 1000))
    _validate(answer)
    return PipelineRun(answer, attempts, judgement)


def _plan_and_execute(question: str, planner: Planner, frames: Frames, runner: Runner) -> tuple[Attempt, ...]:
    attempts: list[Attempt] = []
    hints: tuple[ToolFeedback, ...] = ()
    for _ in range(MAX_PLANS):
        plan = planner.plan(question, hints)
        if not plan.calls:
            raise PipelineError("no_calls", "계획에 도구 호출이 없다")
        executed = execute(plan, frames, runner)
        attempts.append(Attempt(plan, executed))
        hints = feedback(executed)
        if not hints:
            break
    return tuple(attempts)


def _validate(answer: dict[str, Any]) -> None:
    checks = validate_answer(answer)
    answer["validation"] = {
        "schema_ok": False,
        "figures_traceable": checks["figures_traceable"],
        "caveats_applied": checks["caveats_applied"],
        "rule_errors": checks["rule_errors"],
    }
    errors = schema_errors(answer)
    answer["validation"]["schema_ok"] = not errors
    if errors:
        raise PipelineError("schema_invalid", "; ".join(errors))
    if not checks["figures_traceable"]:
        raise PipelineError("not_traceable", "요약 숫자 또는 source_ref가 figures·evidence로 추적되지 않는다")
