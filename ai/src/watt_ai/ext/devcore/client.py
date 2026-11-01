"""OpenAI 호환 `/chat/completions` 도구 호출 어댑터. Ollama·vLLM·furiosa-llm(RNGD)을 같은 코드로 부른다.

응답의 `message.tool_calls`를 읽는다. 서버 파서가 호출을 못 읽어 본문에 `<tool_call>…</tool_call>`이 남으면
본문에서 찾고 `source="content"`로 표시한다(서빙 설정 문제를 따로 셀 수 있게, P2-I03 ②).
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from ..config import ExtLLMSettings

ReplySource = Literal["tool_calls", "content", "none", "invalid"]

_TOOL_CALL = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL)
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


class LLMError(Exception):
    """접속 실패·시간 초과·응답 형식 오류. 계획을 낼 수 없다."""


@dataclass(frozen=True)
class RawCall:
    name: str
    arguments: Mapping[str, Any]


@dataclass(frozen=True)
class ToolCallReply:
    calls: tuple[RawCall, ...]
    source: ReplySource
    latency_s: float
    content: str = ""
    reasoning_chars: int = 0  # 응답 `reasoning`(thinking) 길이. 0이어야 thinking이 꺼진 것
    error: str | None = None  # source="invalid"일 때 파싱 오류


class ChatClient(Protocol):
    model: str

    def complete(self, messages: Sequence[Mapping[str, Any]], tools: Sequence[Mapping[str, Any]]) -> ToolCallReply: ...


def _arguments(raw: Any) -> dict[str, Any]:
    value = json.loads(raw) if isinstance(raw, str) else (raw or {})
    if not isinstance(value, dict):
        raise ValueError("arguments가 객체가 아니다")
    return value


def parse_message(message: Mapping[str, Any], latency_s: float = 0.0) -> ToolCallReply:
    content = message.get("content") or ""
    reasoning = len(message.get("reasoning") or message.get("reasoning_content") or "")
    try:
        if message.get("tool_calls"):
            calls = tuple(
                RawCall(c["function"]["name"], _arguments(c["function"].get("arguments")))
                for c in message["tool_calls"]
            )
            return ToolCallReply(calls, "tool_calls", latency_s, content, reasoning)
        bodies = _TOOL_CALL.findall(_THINK.sub("", content))
        if bodies:
            parsed = [json.loads(body) for body in bodies]
            calls = tuple(RawCall(p["name"], _arguments(p.get("arguments"))) for p in parsed)
            return ToolCallReply(calls, "content", latency_s, content, reasoning)
    except (ValueError, KeyError, TypeError) as error:
        return ToolCallReply((), "invalid", latency_s, content, reasoning, f"{type(error).__name__}: {error}")
    return ToolCallReply((), "none", latency_s, content, reasoning)


@dataclass
class OpenAIChatClient:
    """thinking은 기본으로 끈다(`chat_template_kwargs.enable_thinking=false`, 모르는 서버는 무시).

    `EXT_LLM_EXTRA_BODY`의 키가 우선한다(예: Ollama `{"reasoning_effort": "none"}`).
    """

    settings: ExtLLMSettings
    chat_template_kwargs: dict[str, Any] = field(init=False)

    def __post_init__(self) -> None:
        if not self.settings.enabled:
            raise ValueError("EXT_LLM_BASE_URL·EXT_LLM_MODEL이 비어 있다")
        extra = self.settings.extra_body.get("chat_template_kwargs") or {}
        if not isinstance(extra, dict):
            raise ValueError("EXT_LLM_EXTRA_BODY의 chat_template_kwargs는 객체여야 한다")
        self.chat_template_kwargs = {"enable_thinking": False, **extra}

    @property
    def model(self) -> str:
        return self.settings.model

    def payload(self, messages: Sequence[Mapping[str, Any]], tools: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        return {
            "model": self.settings.model,
            "messages": [dict(m) for m in messages],
            "tools": [dict(t) for t in tools],
            "tool_choice": "auto",
            "temperature": self.settings.temperature,
            **self.settings.extra_body,
            "chat_template_kwargs": self.chat_template_kwargs,
        }

    def complete(self, messages: Sequence[Mapping[str, Any]], tools: Sequence[Mapping[str, Any]]) -> ToolCallReply:
        body = json.dumps(self.payload(messages, tools), ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.settings.api_key:
            headers["Authorization"] = f"Bearer {self.settings.api_key}"
        url = f"{self.settings.base_url}/chat/completions"
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=self.settings.timeout_s) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            raise LLMError(f"{type(error).__name__}: {error}") from error
        latency = time.perf_counter() - started
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as error:
            raise LLMError("응답에 choices[0].message가 없다") from error
        return parse_message(message, latency)
