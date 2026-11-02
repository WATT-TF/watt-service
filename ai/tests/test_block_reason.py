"""답을 내지 못한 사유: 흐름 실패·시도 기록 → 코드·문장. 합성 호출만 쓴다."""

from __future__ import annotations

from watt_ai.core.attempts import Attempt, Trace
from watt_ai.core.block_reason import DROPPED_REQUEST, INTERNAL_ERROR, describe
from watt_ai.core.execution import ExecutedCall
from watt_ai.core.planning import Plan, PlannedCall
from watt_ai.core.substitution import Replacement
from watt_data.query.common import ToolError

CONDITION = {"condition_metric": "기온", "operator": ">=", "threshold": 20}


def failed_attempt(tool="get_x", args=None, code="bad_arguments"):
    call = PlannedCall(tool, args or {})
    return Attempt(Plan((call,), "llm"), (ExecutedCall(call, ToolError(code, "합성 오류", None)),))


def test_condition_call_says_the_condition_was_not_dropped():
    reason = describe("tool_error", Trace((failed_attempt(args=CONDITION),), "tool_error"))
    assert reason.code == "condition_call_failed" and "기온 >= 20" not in reason.text
    registered = {"condition_metric": "평균기온", "operator": ">=", "threshold": 20}
    assert "평균기온 >= 20" in describe("tool_error", Trace((failed_attempt(args=registered),))).text


def test_other_tool_error_names_tool_and_code():
    reason = describe("tool_error", Trace((failed_attempt(),), "tool_error"))
    assert reason.code == "tool_error" and "bad_arguments" in reason.text
    assert "get_x" not in reason.text and "등록되지 않은 도구" in reason.text  # LLM 문자열을 옮기지 않는다
    known = describe("tool_error", Trace((failed_attempt("get_generation"),), "tool_error"))
    assert "get_generation" in known.text


def test_replaced_call_is_not_blamed_only_the_left_one():
    first = failed_attempt(args=CONDITION)
    ok = Attempt(Plan((), "rules"), ())
    gone = Replacement(0, "get_x", "bad_arguments", (0,))
    assert describe("tool_error", Trace((first, ok), "tool_error", (gone,), True)).code == "tool_error"
    left = Replacement(0, "get_x", "bad_arguments", ())
    assert describe("tool_error", Trace((first, ok), "tool_error", (left,), True)).code == "condition_call_failed"


def test_dropped_request_kind():
    assert describe("tool_error", Trace(), DROPPED_REQUEST).code == DROPPED_REQUEST


def test_no_calls_explains_planner_outcome():
    reason = describe("no_calls", Trace((), "empty_plan"))
    assert reason.code == "no_plan" and reason.text.startswith("계획 모델이 도구를 고르지 않았고")
    assert describe("no_calls", Trace()).text.startswith("질문에서")


def test_validation_keeps_rule_codes_not_answer_values():
    errors = ("summary_number_untraced:12,345원", "summary_number_untraced:9일", "figures_not_traceable")
    reason = describe("not_traceable", Trace(), rule_errors=errors)
    assert reason.code == "validation_failed" and "summary_number_untraced, figures_not_traceable" in reason.text
    assert "12,345" not in reason.text
    assert "'값'" not in describe("schema_invalid", Trace()).text


def test_odd_llm_condition_values_are_not_copied():
    for args in (
        {**CONDITION, "condition_metric": "\ud800"},
        {"condition_metric": "평균기온", "operator": ">=", "threshold": "1; x"},
    ):
        text = describe("tool_error", Trace((failed_attempt(args=args),))).text
        assert text.startswith("조건 호출이 실패했고") and "\ud800" not in text


def test_not_implemented_and_unknown_codes():
    trace = Trace((failed_attempt("get_generation", code="not_implemented"),))
    assert "get_generation" in describe("not_implemented", trace).text
    assert describe("모르는_코드", Trace()) is INTERNAL_ERROR


def test_list_shaped_condition_argument_does_not_raise():
    args = {"condition_metric": ["평균기온"], "operator": [">="], "threshold": 1}
    assert describe("tool_error", Trace((failed_attempt(args=args),))).code == "condition_call_failed"


def test_huge_threshold_does_not_raise():
    args = {"condition_metric": "평균기온", "operator": ">=", "threshold": 10**400}
    assert describe("tool_error", Trace((failed_attempt(args=args),))).text.startswith("조건 호출")
