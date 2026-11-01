"""Immutable calculation-result to schema-bound answer boundary."""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Collection, Mapping
from datetime import UTC, datetime
from typing import Any

from watt_contracts import SOURCE_FILES, schema_errors

from .caveat_check import caveat_errors
from .trace import TraceContext, source_refs_valid, untraced_numbers


def _files() -> dict[str, str]:
    # 근거로 쓸 수 있는 제공 파일명은 06 스키마의 source_file enum 이 정한다.
    return {name.split("_")[0]: name for name in SOURCE_FILES}


def _thaw(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_thaw(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return [_thaw(item) for item in value]
    return value


def _grounded_digest(answer: Mapping[str, Any]) -> str:
    payload = {
        key: _thaw(answer.get(key)) for key in ("status", "figures", "evidence", "data_caveats", "answer_summary")
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


class GroundedAnswer(dict[str, Any]):
    """JSON-compatible answer carrying a process-local grounded-data seal."""

    _grounded_digest: str


def validate_answer(
    answer: Mapping[str, Any],
    context: TraceContext | None = None,
    expected_caveats: Collection[str] | None = None,
) -> dict[str, Any]:
    """06 스키마 + 숫자 추적 + caveat 일관성. `context`·`expected_caveats`는 흐름(`pipeline`)이 요청 인자와 판정기 결과로 넘긴다.

    context가 없으면 날짜·설비 번호는 이 답의 figures·evidence에서만 추적한다.
    """
    candidate = _thaw(answer)
    errors = schema_errors(candidate)
    untraced = untraced_numbers(candidate, context)
    traceable = source_refs_valid(candidate) and not untraced
    if not source_refs_valid(candidate):
        errors.append("figures_not_traceable")
    errors += [f"summary_number_untraced:{text}" for text in untraced]
    caveat_problems = caveat_errors(candidate, expected_caveats)
    errors += caveat_problems
    return {
        "schema_ok": not errors,
        "figures_traceable": traceable,
        "caveats_applied": not caveat_problems,
        "rule_errors": errors,
    }


def _normalise_evidence(evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    allowed, result = set(_files().values()), []
    for item in _thaw(evidence):
        if "used_columns" in item and "columns" not in item:
            item["columns"] = item.pop("used_columns")
        if item.get("source_file") not in allowed:
            raise ValueError(f"unsupported evidence source: {item.get('source_file')}")
        result.append(item)
    return result


def _summary(result: Any) -> str:
    values = [f.get("value") for f in result.figures if isinstance(f, Mapping) and f.get("value") is not None]
    return (
        "계산 결과: " + ", ".join(str(value) for value in values) if values else "요청 조건에 해당하는 수치가 없습니다."
    )


def build_answer(
    query_id: str,
    question: str,
    calculation_result: Any,
    *,
    interpretation: str | None = None,
    model: str = "none",
    prompt_version: str = "none",
    started_at: datetime | None = None,
) -> dict[str, Any]:
    started = started_at or datetime.now(UTC)
    answer = GroundedAnswer(
        {
            "query_id": query_id,
            "question": question,
            "status": calculation_result.status,
            "answer_summary": _summary(calculation_result),
            "figures": _thaw(calculation_result.figures),
            "evidence": _normalise_evidence(calculation_result.evidence),
            "data_caveats": list(_thaw(calculation_result.data_caveats)),
            "interpretation": interpretation,
            "chart": None,
            "meta": {
                "model": model,
                "prompt_version": prompt_version,
                "generated_at": started.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                "latency_ms": 0,
            },
            "validation": {"schema_ok": False, "figures_traceable": False, "caveats_applied": False, "rule_errors": []},
        }
    )
    answer["validation"] = validate_answer(answer)
    if not answer["validation"]["schema_ok"]:
        raise ValueError("answer contract violation: " + "; ".join(answer["validation"]["rule_errors"]))
    answer._grounded_digest = _grounded_digest(answer)
    return answer


def explain_answer(answer: Mapping[str, Any], interpretation: str | None) -> dict[str, Any]:
    seal = getattr(answer, "_grounded_digest", None)
    if seal is not None and seal != _grounded_digest(answer):
        raise ValueError("grounded calculation result was mutated")
    result = GroundedAnswer(copy.deepcopy(dict(answer)))
    result["interpretation"] = interpretation
    result["validation"] = validate_answer(result)
    if not result["validation"]["schema_ok"]:
        raise ValueError("explanation produced an invalid answer")
    result._grounded_digest = _grounded_digest(result)
    return result
