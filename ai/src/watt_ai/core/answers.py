"""Immutable calculation-result to schema-bound answer boundary."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any

from watt_contracts import SOURCE_FILES, schema_errors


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


def _numbers(text: str) -> list[float]:
    return [float(x.replace(",", "")) for x in re.findall(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?", text)]


def _same_number(left: float, right: Any) -> bool:
    try:
        return left == float(right)
    except (TypeError, ValueError):
        return False


def _grounded_digest(answer: Mapping[str, Any]) -> str:
    payload = {
        key: _thaw(answer.get(key)) for key in ("status", "figures", "evidence", "data_caveats", "answer_summary")
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


class GroundedAnswer(dict[str, Any]):
    """JSON-compatible answer carrying a process-local grounded-data seal."""

    _grounded_digest: str


def _traceable(answer: Mapping[str, Any]) -> bool:
    figures, evidence, summary = answer.get("figures"), answer.get("evidence"), answer.get("answer_summary")
    if not isinstance(figures, list) or not isinstance(evidence, list) or not isinstance(summary, str):
        return False
    values = [f.get("value") for f in figures if isinstance(f, Mapping)]
    if len(values) != len(figures) or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in values):
        return False
    for figure in figures:
        ref = figure.get("source_ref")
        if isinstance(ref, bool) or not isinstance(ref, int) or not 0 <= ref < len(evidence):
            return False
    return all(any(_same_number(number, value) for value in values) for number in _numbers(summary))


def _date_range(answer: Mapping[str, Any]) -> tuple[date | None, date | None]:
    starts, ends = [], []
    try:
        for figure in answer.get("figures", []):
            if figure.get("period_start"):
                starts.append(date.fromisoformat(figure["period_start"]))
            if figure.get("period_end"):
                ends.append(date.fromisoformat(figure["period_end"]))
    except (AttributeError, TypeError, ValueError):
        return None, None
    return (min(starts) if starts else None, max(ends) if ends else None)


def caveats_are_applicable(answer: Mapping[str, Any]) -> bool:
    caveats = answer.get("data_caveats")
    if not isinstance(caveats, list) or len(caveats) != len(set(caveats)):
        return False
    if answer.get("status") == "refused":
        return caveats == ["OUT_OF_SCOPE"] and not answer.get("figures") and not answer.get("evidence")
    if answer.get("status") == "partial" and not answer.get("figures"):
        return bool(answer.get("evidence")) and set(caveats) <= {
            "NO_WEATHER_2026",
            "SHORT_HISTORY_FACILITY",
            "NO_IRRADIANCE_BEFORE_2024_03",
            "UNOBSERVED_GENERATION",
            "MISSING_REQUESTED_DATES",
        }
    if "OUT_OF_SCOPE" in caveats:
        return False
    text = " ".join(
        str(f.get("name", "")) + " " + str(f.get("formula", "")) for f in answer.get("figures", [])
    ).casefold()
    start, end = _date_range(answer)
    facilities = {f.get("facility_id") for f in answer.get("figures", [])}
    weather = any(
        x in text
        for x in (
            "weather",
            "irradiance",
            "sunshine",
            "precipitation",
            "temperature",
            "기상",
            "일사",
            "일조",
            "강수",
            "기온",
        )
    )
    generation = any(x in text for x in ("generation", "발전", "kwh"))
    rules = {
        "ESTIMATED_SETTLEMENT": any(x in text for x in ("settlement", "정산")),
        "CAPACITY_FACTOR_SIMPLE": any(x in text for x in ("utilization", "이용률")),
        "NO_IRRADIANCE_BEFORE_2024_03": weather and start is not None and start < date(2024, 3, 7),
        "NO_WEATHER_2026": weather
        and start is not None
        and end is not None
        and start <= date(2026, 8, 31)
        and end >= date(2026, 1, 1),
        "UNIT_CORRECTED_2025H1": generation
        and start is not None
        and end is not None
        and start <= date(2025, 6, 30)
        and end >= date(2025, 1, 1),
        "SHORT_HISTORY_FACILITY": any(str(f).endswith(("06", "07")) for f in facilities if f),
    }
    expected = {key for key, applies in rules.items() if applies}
    return set(caveats) <= set(rules) | {
        "ZERO_OR_MISSING_DAYS",
        "UNOBSERVED_GENERATION",
        "MISSING_REQUESTED_DATES",
    } and expected <= set(caveats)


def validate_answer(answer: Mapping[str, Any]) -> dict[str, Any]:
    candidate = _thaw(answer)
    errors = schema_errors(candidate)
    traceable, caveats = _traceable(candidate), caveats_are_applicable(candidate)
    if not traceable:
        errors.append("figures_not_traceable")
    if not caveats:
        errors.append("caveats_not_applicable")
    return {"schema_ok": not errors, "figures_traceable": traceable, "caveats_applied": caveats, "rule_errors": errors}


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
