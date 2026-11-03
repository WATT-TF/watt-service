"""패러프레이즈 판정(`eval.paraphrase.grade`): 기준 답 대조·예비 경로 표시. 합성 답만 쓴다."""

from __future__ import annotations

from watt_ai.eval.paraphrase.grade import from_answer, from_error, grade

TRACE_LLM = {"plan_source": "llm", "fallback_reason": None, "model": "m", "prompt_version": "plan_v1", "plans": []}
TRACE_RULES = {**TRACE_LLM, "plan_source": "rules", "fallback_reason": "empty_plan"}


def _fig(value: float, name: str = "기간 합계", facility: str | None = "F1") -> dict:
    return {"name": name, "value": value, "unit": "kWh", "facility_id": facility, "period_start": "2025-01-01",
            "period_end": "2025-01-31"}  # fmt: skip


def _answer(status: str, *figures: dict) -> dict:
    return {"status": status, "figures": list(figures)}


def test_same_status_and_figures_pass():
    ref = from_answer(_answer("answered", _fig(1.0)), TRACE_LLM)
    out = from_answer(_answer("answered", _fig(1.0 + 1e-9), _fig(2.0, "추가")), TRACE_LLM)
    result = grade(out, [ref])
    assert (result.passed, result.reason, result.fallback) == (True, "ok", False)


def test_figure_name_is_ignored_but_value_is_not():
    ref = from_answer(_answer("answered", _fig(26.3, "최솟값")), TRACE_LLM)
    assert grade(from_answer(_answer("answered", _fig(26.3, "2024-08-31")), TRACE_LLM), [ref]).passed
    assert grade(from_answer(_answer("answered", _fig(26.4, "최솟값")), TRACE_LLM), [ref]).reason == "figures"


def test_missing_reference_figure_fails_on_figures():
    ref = from_answer(_answer("answered", _fig(1.0)), TRACE_LLM)
    out = from_answer(_answer("answered", _fig(1.0, facility="F2")), TRACE_LLM)
    assert grade(out, [ref]).reason == "figures"


def test_status_mismatch_and_error_reasons():
    ref = from_answer(_answer("refused"), TRACE_LLM)
    assert grade(from_answer(_answer("answered", _fig(1.0)), TRACE_LLM), [ref]).reason == "status"
    assert grade(from_error("tool_error_exhausted", TRACE_LLM), [ref]).reason == "error"


def test_any_accepted_reference_passes_and_broken_references_are_flagged():
    broken = from_error("caveats_invalid", None)
    alt = from_answer(_answer("answered", _fig(3.0)), TRACE_LLM)
    out = from_answer(_answer("answered", _fig(3.0)), TRACE_LLM)
    assert grade(out, [broken, alt]).passed
    assert grade(out, [broken]).reason == "reference_error"


def test_rules_plan_is_marked_fallback_even_when_passing():
    ref = from_answer(_answer("answered", _fig(1.0)), TRACE_LLM)
    result = grade(from_answer(_answer("answered", _fig(1.0)), TRACE_RULES), [ref])
    assert result.passed and result.fallback
