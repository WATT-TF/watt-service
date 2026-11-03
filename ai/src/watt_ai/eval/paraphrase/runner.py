"""세트 실행: 문항마다 채점 경로(`service.answer_run`)와 정답 계획 기준 답을 같은 흐름 구성으로 만들어 판정한다.

기준 답은 정답 호출을 그대로 내는 계획기로 `run_question`을 돌린 결과다(예비 경로 없음). 숫자는 양쪽 모두
`watt_data.query`가 계산한다 — 이 도구는 계획(도구·인자)이 어긋나 답이 달라지는지만 본다.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from watt_ai.core.planning import Plan, PlannedCall, ToolFeedback
from watt_ai.core.service import AnswerError, answer_run, pipeline_options, run_question
from watt_ai.ext.finetune.templates import Call
from watt_data.query.frames import Frames

from .grade import Grade, Outcome, from_answer, from_error, grade
from .items import ParaItem

REFERENCE = "reference"


class FixedPlanner:
    """정해 둔 호출을 그대로 내는 계획기(재계획에도 같은 계획)."""

    def __init__(self, calls: Sequence[Call]) -> None:
        self._plan = Plan(tuple(PlannedCall(c.name, c.arguments) for c in calls), "llm", REFERENCE, REFERENCE)

    def plan(self, question: str, feedback: Sequence[ToolFeedback] = ()) -> Plan:
        return self._plan


def reference(item: ParaItem, calls: Sequence[Call], frames: Frames) -> Outcome:
    try:
        run = run_question(item.item_id, item.question, frames, FixedPlanner(calls), None, **pipeline_options(frames))
    except AnswerError as error:
        return from_error(error.code, error.trace)
    return from_answer(run.answer, run.trace.to_dict())


def system(item: ParaItem, frames: Frames) -> Outcome:
    started = time.perf_counter()
    try:
        run = answer_run(item.item_id, item.question, frames_loader=lambda: frames)
    except AnswerError as error:
        return from_error(error.code, error.trace, _elapsed(started))
    return from_answer(run.answer, run.trace, _elapsed(started))


def _elapsed(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


@dataclass(frozen=True)
class ItemResult:
    item: ParaItem
    outcome: Outcome
    grade: Grade
    references: tuple[Outcome, ...]

    def to_dict(self) -> dict[str, Any]:
        o, g = self.outcome, self.grade
        return {
            "item_id": self.item.item_id,
            "question": self.item.question,
            "group": self.item.group,
            "template_id": self.item.template_id,
            "holdout": list(self.item.holdout),
            "passed": g.passed,
            "reason": g.reason,
            "fallback": g.fallback,
            "fallback_reason": o.fallback_reason,
            "status": o.status,
            "error_code": o.error_code,
            "expected_status": [r.status for r in self.references],
            "calls": list(o.calls),
            "expected_calls": [[{"tool": c.name, "arguments": c.arguments} for c in p] for p in self.item.plans],
            "model": o.model,
            "prompt_version": o.prompt_version,
            "latency_ms": o.latency_ms,
        }


def evaluate(item: ParaItem, frames: Frames) -> ItemResult:
    references = tuple(reference(item, calls, frames) for calls in item.plans)
    outcome = system(item, frames)
    return ItemResult(item, outcome, grade(outcome, references), references)


def run_items(
    items: Sequence[ParaItem],
    frames: Frames,
    *,
    workers: int = 1,
    progress: Callable[[ItemResult], None] | None = None,
) -> list[ItemResult]:
    def one(item: ParaItem) -> ItemResult:
        result = evaluate(item, frames)
        if progress:
            progress(result)
        return result

    if workers <= 1:
        return [one(i) for i in items]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(one, items))
