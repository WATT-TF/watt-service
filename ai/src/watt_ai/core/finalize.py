"""실행을 마친 호출들 → 06 답 조립·검증. 흐름(`pipeline`)의 마지막 단계."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from watt_contracts import schema_errors
from watt_data.query.frames import Frames
from watt_data.query.judgement import Judgement

from .answers import validate_answer
from .assembly import assemble
from .execution import ExecutedCall
from .interpretation import interpret, reason_calls
from .planning import Plan
from .summary import SummaryParts, summary_parts
from .validation_context import build_context


class AnswerInvalid(Exception):
    """조립한 답이 검증을 못 넘음. `code`: schema_invalid · not_traceable · caveats_invalid."""

    def __init__(self, code: str, message: str, rule_errors: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.code, self.rule_errors = code, rule_errors


def build(
    query_id: str,
    question: str,
    plan: Plan,
    executed: Sequence[ExecutedCall],
    judgement: Judgement,
    frames: Frames,
    generated_at: datetime,
    clauses: Sequence[str] = (),
) -> tuple[dict[str, Any], SummaryParts]:
    """답과 요약 조각(서술기가 다시 쓸 `head`와 그대로 둘 `tail`)."""
    assembled = assemble(executed, judgement, frames)
    interpretation = interpret(question, executed)
    supporting = reason_calls(question, executed) if interpretation else frozenset()
    parts = summary_parts(assembled, executed, judgement, frames, clauses, supporting)
    answer = {
        "query_id": query_id,
        "question": question,
        "status": assembled.status,
        "answer_summary": parts.text,
        "figures": list(assembled.figures),
        "evidence": list(assembled.evidence),
        "data_caveats": list(assembled.caveats),
        "interpretation": interpretation,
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
    return answer, parts


def validate(answer: dict[str, Any], plan: Plan, judgement: Judgement, frames: Frames) -> None:
    """검증 결과를 `answer["validation"]`에 실측으로 쓰고, 출력할 수 없으면 `AnswerInvalid`로 차단한다."""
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
        raise AnswerInvalid("schema_invalid", "; ".join(schema))
    if not checks["figures_traceable"]:
        message = "; ".join(checks["rule_errors"]) or "source_ref 또는 요약 숫자 추적 실패"
        raise AnswerInvalid("not_traceable", message, tuple(checks["rule_errors"]))
    if not checks["caveats_applied"]:
        rules = tuple(checks["rule_errors"])
        raise AnswerInvalid("caveats_invalid", "; ".join(rules), rules)


def passes(answer: dict[str, Any], plan: Plan, judgement: Judgement, frames: Frames) -> bool:
    """`validate`를 넘는지만 본다(서술기 문장 채택 판단용)."""
    try:
        validate(answer, plan, judgement, frames)
    except AnswerInvalid:
        return False
    return True
