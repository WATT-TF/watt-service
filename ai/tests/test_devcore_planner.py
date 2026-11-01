"""개발용 core 계획기(`ext.devcore.planner`): `Planner` 경계, 재계획 메시지. 가짜 클라이언트만 쓴다."""

from __future__ import annotations

from watt_ai.core.planning import ToolFeedback
from watt_ai.ext.devcore.client import RawCall, ToolCallReply
from watt_ai.ext.devcore.planner import ExtLLMPlanner


class FakeClient:
    model = "fake-model"

    def __init__(self, *replies):
        self.replies, self.sent = list(replies), []

    def complete(self, messages, tools):
        self.sent.append([dict(m) for m in messages])
        return self.replies.pop(0)


def _reply(*calls):
    return ToolCallReply(tuple(RawCall(name, args) for name, args in calls), "tool_calls", 0.1)


def test_plan_is_llm_plan_with_model_and_prompt_version():
    client = FakeClient(_reply(("get_smp", {"kind": "육지"})))
    plan = ExtLLMPlanner(client, "시스템", [{"type": "function"}]).plan("합성 질문")
    assert plan.source == "llm" and plan.model == "fake-model" and plan.prompt_version == "plan_v2"
    assert [(c.tool, dict(c.args)) for c in plan.calls] == [("get_smp", {"kind": "육지"})]
    assert [m["role"] for m in client.sent[0]] == ["system", "user"]


def test_replan_resends_question_with_previous_calls_errors_and_allowed_args():
    client = FakeClient(_reply(("get_smp", {"kind": "x"})), _reply(("get_smp", {"kind": "육지"})), _reply())
    tools = [
        {
            "type": "function",
            "function": {"name": "get_smp", "parameters": {"properties": {"kind": {}, "start_date": {}}}},
        }
    ]
    planner = ExtLLMPlanner(client, "시스템", tools)
    planner.plan("합성 질문")
    planner.plan("합성 질문", [ToolFeedback(0, "get_smp", {"code": "invalid_args"})])
    retry = client.sent[1]
    assert [m["role"] for m in retry] == ["system", "user"]  # 이어 붙이지 않고 새로 보낸다
    content = retry[-1]["content"]
    assert content.startswith("합성 질문\n\n앞 계획") and '"kind": "x"' in content and "invalid_args" in content
    assert '{"get_smp": ["kind", "start_date"]}' in content
    assert len(planner.replies) == 2
    planner.plan("다른 합성 질문")
    assert client.sent[2][-1]["content"] == "다른 합성 질문" and len(planner.replies) == 1


def test_no_calls_gives_empty_plan():
    assert ExtLLMPlanner(FakeClient(_reply()), "s", []).plan("q").calls == ()
