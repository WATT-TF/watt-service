"""LLM 계획기(`core.planning.llm`) — 가짜 클라이언트만 쓴다(LLM 없음). 질문은 합성 패러프레이즈다."""

from __future__ import annotations

import pytest

from watt_ai.core.llm import LLMError, RawCall, ToolCallReply
from watt_ai.core.planning import Planner, ToolFeedback
from watt_ai.core.planning.llm import LLMPlanner, PlanUnavailable, replan_message, tool_parameters
from watt_ai.core.planning.tool_defs import tool_definitions
from watt_ai.core.prompts import RenderedPrompt

PROMPT = RenderedPrompt("plan_vX", "합성 시스템 프롬프트")
TOOLS = tool_definitions()


class FakeClient:
    model = "fake-model"

    def __init__(self, *replies):
        self.replies, self.sent, self.timeouts = list(replies), [], []

    def complete(self, messages, tools, *, timeout_s=None):
        self.sent.append([dict(m) for m in messages])
        self.timeouts.append(timeout_s)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _reply(*calls, model="served-model"):
    return ToolCallReply(tuple(RawCall(name, args) for name, args in calls), "tool_calls", model, 0.1)


GEN_A = ("get_generation", {"start_date": "2024-03", "end_date": "2024-03", "facility_ids": ["XA-PV01"]})
GEN_B = ("get_generation", {"start_date": "2024-04", "end_date": "2024-04", "facility_ids": ["XA-PV01"]})


def test_llm_planner_satisfies_planner_protocol():
    planner: Planner = LLMPlanner(FakeClient(), PROMPT, TOOLS)
    assert planner.prompt_version == "plan_vX"


def test_first_plan_sends_rendered_prompt_and_question_unchanged():
    client = FakeClient(_reply(GEN_A))
    plan = LLMPlanner(client, PROMPT, TOOLS).plan("가람 1호기 3월 발전량 알려줘")
    assert client.sent[0] == [
        {"role": "system", "content": "합성 시스템 프롬프트"},
        {"role": "user", "content": "가람 1호기 3월 발전량 알려줘"},
    ]
    assert plan.source == "llm" and plan.model == "served-model" and plan.prompt_version == "plan_vX"
    assert [(c.tool, dict(c.args)) for c in plan.calls] == [GEN_A]
    assert plan.calls[0].purpose is None


def test_multi_tool_plan_keeps_call_order():
    smp = ("get_smp", {"start_date": "2024-03", "end_date": "2024-03", "kind": "SMP_최대"})
    plan = LLMPlanner(FakeClient(_reply(GEN_A, GEN_B, smp)), PROMPT, TOOLS).plan("3·4월 발전량과 3월 최고 SMP 비교")
    assert [(c.tool, dict(c.args)) for c in plan.calls] == [GEN_A, GEN_B, smp]


def test_model_falls_back_to_client_model_when_reply_has_none():
    plan = LLMPlanner(FakeClient(_reply(GEN_A, model="")), PROMPT, TOOLS).plan("합성 질문")
    assert plan.model == "fake-model"


@pytest.mark.parametrize("reason", ["connection", "timeout", "bad_response"])
def test_llm_failure_becomes_plan_unavailable_with_fallback_reason(reason):
    planner = LLMPlanner(FakeClient(LLMError(reason, "합성 실패")), PROMPT, TOOLS)
    with pytest.raises(PlanUnavailable) as caught:
        planner.plan("합성 질문")
    assert caught.value.reason == reason


def test_empty_plan_is_plan_unavailable():
    with pytest.raises(PlanUnavailable) as caught:
        LLMPlanner(FakeClient(_reply()), PROMPT, TOOLS).plan("합성 질문")
    assert caught.value.reason == "empty_plan"


def test_remaining_time_is_passed_as_call_timeout():
    client = FakeClient(_reply(GEN_A))
    LLMPlanner(client, PROMPT, TOOLS, remaining=lambda: 12.5).plan("합성 질문")
    assert client.timeouts == [12.5]


def test_replan_appends_previous_calls_errors_and_allowed_arguments():
    bad = ("get_generation", {"start_date": "2024-03", "end_date": "2024-03", "aggregation": "sum"})
    client = FakeClient(_reply(bad), _reply(GEN_A))
    planner = LLMPlanner(client, PROMPT, TOOLS)
    planner.plan("가람 1호기 3월 발전량")
    error = {"error": "bad_arguments", "message": "get_generation에 없는 인자: aggregation", "field": "aggregation"}
    plan = planner.plan("가람 1호기 3월 발전량", [ToolFeedback(0, "get_generation", error)])
    user = client.sent[1][1]["content"]
    assert user.startswith("가람 1호기 3월 발전량\n\n")
    assert '"aggregation": "sum"' in user and "bad_arguments" in user
    assert '"get_generation": [' in user and "facility_ids" in user
    assert client.sent[1][0]["content"] == "합성 시스템 프롬프트"
    assert [(c.tool, dict(c.args)) for c in plan.calls] == [GEN_A]


def test_new_question_forgets_previous_plan():
    client = FakeClient(_reply(GEN_A), _reply(GEN_B))
    planner = LLMPlanner(client, PROMPT, TOOLS)
    planner.plan("첫 합성 질문")
    planner.plan("둘째 합성 질문")
    assert client.sent[1][1]["content"] == "둘째 합성 질문"


def test_replan_message_only_lists_arguments_of_failed_tools():
    parameters = tool_parameters(TOOLS)
    message = replan_message([], [ToolFeedback(0, "get_smp", {"error": "bad_arguments"})], parameters)
    assert '"get_smp"' in message and '"get_generation"' not in message
    assert set(parameters) == {t["function"]["name"] for t in TOOLS}
