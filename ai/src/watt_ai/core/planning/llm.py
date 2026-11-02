"""LLM 도구 계획(주 경로): 질문 → 도구 호출 목록(`Plan`). 숫자를 계산하지 않고 도구 이름·인자만 낸다.

- system 프롬프트는 `core.prompts.plan_prompt`가 렌더한 문자열 그대로, user 메시지는 질문 그대로 보낸다.
  파인튜닝 모델은 학습 때와 같은 문자열을 받아야 하므로 첫 계획에 힌트 등 다른 문장을 덧붙이지 않는다.
- 여러 도구 호출을 한 응답으로 받는다(복합 질의). 호출 순서가 곧 계획 순서다.
- 재계획(도구 오류·인자 검증 지적)은 질문 뒤에 앞 계획의 호출·오류·그 도구의 인자 이름을 붙여 새로 보낸다.
  대화를 이어 붙이거나 tool 역할 메시지를 쓰지 않는다(서버마다 tool_call id 처리가 달라 형식 문제를 하나 더 만들지 않게).
  재계획 횟수는 흐름(`pipeline.MAX_PLANS`)이 정한다 — DEC-20261031-01 결정 4(도구 오류 재계획 1회).
- 후속 계획(`follow_up`)도 같은 방식으로 질문 뒤에 순위 결과를 붙여 보낸다. 빈 응답은 `PlanUnavailable`이 아니라 빈 계획으로 돌려준다.
- 계획을 낼 수 없으면 `PlanUnavailable(reason)`을 낸다. `reason`은 DEC-20261027-03 "예비 경로 발동 조건"의
  `fallback_reason`이다: connection · timeout · bad_response(`LLMError.reason` 그대로) · empty_plan(도구 호출 0개).
  규칙 해석기로 넘기는 연결은 흐름(`pipeline`)이 한다.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Literal

from ..llm import ChatClient, LLMError, RawCall
from ..prompts import RenderedPrompt
from .base import Plan, PlannedCall, RankedCall, ToolFeedback

UnavailableReason = Literal["connection", "timeout", "bad_response", "empty_plan"]


class PlanUnavailable(Exception):
    """LLM이 유효한 계획을 내지 못함. 예비 경로(규칙 해석기) 발동 사유를 `reason`에 담는다."""

    def __init__(self, reason: UnavailableReason, message: str) -> None:
        super().__init__(message)
        self.reason: UnavailableReason = reason

    def __str__(self) -> str:
        return f"{self.reason}: {self.args[0]}"


def tool_parameters(tools: Sequence[Mapping[str, Any]]) -> dict[str, list[str]]:
    """도구 이름 → 선언된 인자 이름(선언 순서)."""
    return {
        t["function"]["name"]: list(t["function"].get("parameters", {}).get("properties", {}))
        for t in tools
        if "function" in t
    }


def replan_message(
    previous: Sequence[PlannedCall], feedback: Sequence[ToolFeedback], parameters: Mapping[str, list[str]]
) -> str:
    """재계획 요청 문장. 숫자는 앞 계획의 인자와 도구 오류에 있던 값만 들어간다(새로 만들지 않는다)."""
    calls = [{"name": c.tool, "arguments": dict(c.args)} for c in previous]
    errors = [{"index": f.index, "tool": f.tool, "error": dict(f.error)} for f in feedback]
    allowed = {f.tool: parameters[f.tool] for f in feedback if f.tool in parameters}
    return (
        "앞 계획의 도구 호출 중 오류가 난 것이 있다. 오류를 고쳐 필요한 도구 호출 전체를 다시 도구 호출로 내라. "
        "설명 문장은 쓰지 않는다. 인자 이름은 도구 선언에 있는 것만 쓴다.\n"
        f"앞 계획: {json.dumps(calls, ensure_ascii=False)}\n"
        f"오류: {json.dumps(errors, ensure_ascii=False)}\n"
        f"오류가 난 도구의 인자: {json.dumps(allowed, ensure_ascii=False)}"
    )


def follow_up_message(ranked: Sequence[RankedCall], feedback: Sequence[ToolFeedback]) -> str:
    """후속 계획 요청 문장. 숫자는 순위 결과에 있던 값만 그대로 들어간다(새로 만들지 않는다)."""
    results = [
        {"arguments": dict(r.args), "rows": [{"date": row.date, "value": row.value} for row in r.rows]} for r in ranked
    ]
    text = (
        "get_daily_ranking을 이미 호출했고 결과가 아래에 있다. 순위는 다시 호출하지 않는다. 질문에서 아직 구하지 않은 값을 구하는 "
        "도구 호출만 내라. 더 구할 값이 없으면 도구를 호출하지 않는다. 설명 문장은 쓰지 않는다.\n"
        "- 순위로 고른 날들을 묶어 다른 항목을 집계할 때: 순위 호출 하나마다 get_conditional_summary를 하나 낸다. "
        "condition_metric은 순위의 metric, 기간은 순위와 같게, operator는 top이면 >=, bottom이면 <=, "
        "threshold는 그 순위 rows 마지막 행의 value를 고치거나 반올림하지 않고 그대로 옮긴다.\n"
        "- 순위로 고른 어느 날의 다른 값을 구할 때: 그 값의 도구를 start_date와 end_date 모두 그 행의 date로 호출한다.\n"
        "- 설비 인자는 설비ID를 나열하지 않고 질문의 범위대로 본부·설치유형 이름을 넣는다. 전체 설비면 facility_ids를 생략한다.\n"
        f"순위 결과: {json.dumps(results, ensure_ascii=False)}"
    )
    if feedback:
        errors = [{"tool": f.tool, "error": dict(f.error)} for f in feedback]
        text += f"\n앞 후속 계획의 오류: {json.dumps(errors, ensure_ascii=False)}"
    return text


def to_planned(calls: Sequence[RawCall]) -> tuple[PlannedCall, ...]:
    """LLM 호출 → 계획 호출. 인자는 고치지 않는다(검사는 registry·인자 검증이 한다). 월별 목적은 series(None)."""
    return tuple(PlannedCall(c.name, c.arguments) for c in calls)


class LLMPlanner:
    """`Planner` 구현. 질문 하나 안에서 앞 계획을 기억한다(재계획 문장에 쓴다). 새 질문(피드백 없음)이면 비운다.

    `remaining`은 문항 데드라인까지 남은 초(없으면 None)를 돌려준다. 호출 제한 = min(`LLM_TIMEOUT_S`, 남은 시간).
    """

    def __init__(
        self,
        client: ChatClient,
        prompt: RenderedPrompt,
        tools: Sequence[Mapping[str, Any]],
        *,
        remaining: Callable[[], float | None] = lambda: None,
    ) -> None:
        self._client, self._prompt, self._tools = client, prompt, [dict(t) for t in tools]
        self._parameters = tool_parameters(self._tools)
        self._remaining = remaining
        self._previous: tuple[PlannedCall, ...] = ()

    @property
    def prompt_version(self) -> str:
        return self._prompt.version

    def messages(self, question: str, feedback: Sequence[ToolFeedback] = ()) -> list[dict[str, str]]:
        content = question
        if feedback:
            content = f"{question}\n\n{replan_message(self._previous, feedback, self._parameters)}"
        return [{"role": "system", "content": self._prompt.text}, {"role": "user", "content": content}]

    def plan(self, question: str, feedback: Sequence[ToolFeedback] = ()) -> Plan:
        if not feedback:
            self._previous = ()
        try:
            reply = self._client.complete(self.messages(question, feedback), self._tools, timeout_s=self._remaining())
        except LLMError as error:
            raise PlanUnavailable(error.reason, str(error)) from error
        calls = to_planned(reply.calls)
        if not calls:
            raise PlanUnavailable("empty_plan", "LLM 응답에 도구 호출이 없다")
        self._previous = calls
        return Plan(calls, "llm", reply.model or self._client.model, self._prompt.version)

    def follow_up(self, question: str, ranked: Sequence[RankedCall], feedback: Sequence[ToolFeedback] = ()) -> Plan:
        content = f"{question}\n\n{follow_up_message(ranked, feedback)}"
        messages = [{"role": "system", "content": self._prompt.text}, {"role": "user", "content": content}]
        try:
            reply = self._client.complete(messages, self._tools, timeout_s=self._remaining())
        except LLMError as error:
            raise PlanUnavailable(error.reason, str(error)) from error
        return Plan(to_planned(reply.calls), "llm", reply.model or self._client.model, self._prompt.version)
