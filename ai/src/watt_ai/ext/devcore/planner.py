"""확장 LLM 계획기: `core.planning.Planner` 구현. 질문 → 도구 호출 목록(`Plan`)만 낸다.

재계획 때는 질문 뒤에 앞 계획의 호출·도구 오류(`ToolFeedback`)·그 도구의 인자 이름을 붙여 새로 보낸다
(user 메시지를 이어 붙이면 모델이 도구 대신 설명 문장으로 답하는 경우가 많았다).
tool 역할 메시지는 쓰지 않는다(서버마다 tool_call id 처리가 달라 형식 문제를 하나 더 만들지 않게).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from watt_ai.core.planning import Plan, PlannedCall, ToolFeedback

from .client import ChatClient, RawCall, ToolCallReply
from .prompt import PROMPT_VERSION


def _parameters(tools: Sequence[Mapping[str, Any]]) -> dict[str, list[str]]:
    return {
        t["function"]["name"]: list(t["function"].get("parameters", {}).get("properties", {}))
        for t in tools
        if "function" in t
    }


def _replan_message(
    previous: Sequence[RawCall], feedback: Sequence[ToolFeedback], parameters: Mapping[str, list[str]]
) -> str:
    calls = [{"name": c.name, "arguments": dict(c.arguments)} for c in previous]
    errors = [{"index": f.index, "tool": f.tool, "error": dict(f.error)} for f in feedback]
    allowed = {f.tool: parameters[f.tool] for f in feedback if f.tool in parameters}
    return (
        "앞 계획의 도구 호출 중 오류가 난 것이 있다. 오류를 고쳐 필요한 도구 호출 전체를 다시 도구 호출로 내라. "
        "설명 문장은 쓰지 않는다. 인자 이름은 도구 선언에 있는 것만 쓴다.\n"
        f"앞 계획: {json.dumps(calls, ensure_ascii=False)}\n"
        f"오류: {json.dumps(errors, ensure_ascii=False)}\n"
        f"오류가 난 도구의 인자: {json.dumps(allowed, ensure_ascii=False)}"
    )


class ExtLLMPlanner:
    def __init__(
        self,
        client: ChatClient,
        system: str,
        tools: Sequence[Mapping[str, Any]],
        *,
        prompt_version: str = PROMPT_VERSION,
    ) -> None:
        self._client, self._system, self._tools = client, system, list(tools)
        self._prompt_version = prompt_version
        self._messages: list[dict[str, Any]] = []
        self._previous: tuple[RawCall, ...] = ()
        self.replies: list[ToolCallReply] = []  # 지금 질문의 시도별 응답(진단용)

    @property
    def prompt_version(self) -> str:
        return self._prompt_version

    def plan(self, question: str, feedback: Sequence[ToolFeedback] = ()) -> Plan:
        content = question
        if not feedback:
            self.replies = []
        else:
            content = f"{question}\n\n{_replan_message(self._previous, feedback, _parameters(self._tools))}"
        self._messages = [{"role": "system", "content": self._system}, {"role": "user", "content": content}]
        reply = self._client.complete(self._messages, self._tools)
        self.replies.append(reply)
        self._previous = reply.calls
        calls = tuple(PlannedCall(c.name, c.arguments) for c in reply.calls)
        return Plan(calls, "llm", self._client.model, self._prompt_version)
