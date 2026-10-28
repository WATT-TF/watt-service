"""OpenAI 호환 `/chat/completions` 도구 호출. Ollama·vLLM(GPU)·furiosa-llm(RNGD)을 같은 코드로 부른다.

응답의 `message.tool_calls`를 읽는다. 서버 파서가 도구 호출을 못 읽어 본문에 `<tool_call>…</tool_call>`이
남은 경우는 본문에서 찾고 `parse_source="content"`로 표시한다(서빙 설정 문제를 따로 셀 수 있게).
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from typing import Any, Protocol

from watt_ai.ext.config import ExtLLMSettings

from .types import PlannedCall, Prediction

_TOOL_CALL = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL)
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


class PlanClient(Protocol):
    def plan(self, system: str, question: str, tools: Sequence[dict[str, Any]]) -> Prediction: ...


def _arguments(raw: Any) -> dict[str, Any]:
    value = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(value, dict):
        raise ValueError("arguments가 객체가 아니다")
    return value


def parse_message(message: dict[str, Any]) -> tuple[tuple[PlannedCall, ...], str]:
    """(호출들, parse_source). JSON이 깨졌으면 ((), "invalid")."""
    tool_calls = message.get("tool_calls") or []
    content = message.get("content") or ""
    try:
        if tool_calls:
            calls = tuple(
                PlannedCall(c["function"]["name"], _arguments(c["function"].get("arguments") or {})) for c in tool_calls
            )
            return calls, "tool_calls"
        bodies = _TOOL_CALL.findall(_THINK.sub("", content))
        if bodies:
            parsed = [json.loads(body) for body in bodies]
            return tuple(PlannedCall(p["name"], _arguments(p.get("arguments") or {})) for p in parsed), "content"
    except (ValueError, KeyError, TypeError):
        return (), "invalid"
    return (), "none"


def merge_chat_template_kwargs(extra_body: dict[str, Any], *, thinking: bool) -> dict[str, Any]:
    """요청마다 보낼 chat_template_kwargs. `enable_thinking`은 학습 데이터(summary.json render.thinking) 값으로 고정한다.

    EXT_LLM_EXTRA_BODY의 chat_template_kwargs 다른 키는 살리고, enable_thinking이 학습 값과 다르면 멈춘다
    (학습과 다른 thinking 설정으로 잰 결과가 조용히 섞이지 않게).
    """
    extra = extra_body.get("chat_template_kwargs") or {}
    if not isinstance(extra, dict):
        raise ValueError("EXT_LLM_EXTRA_BODY의 chat_template_kwargs는 객체여야 한다")
    if "enable_thinking" in extra and bool(extra["enable_thinking"]) != thinking:
        raise ValueError(
            f"EXT_LLM_EXTRA_BODY의 enable_thinking={extra['enable_thinking']}가 학습 데이터 thinking={thinking}와 다르다"
        )
    return {**extra, "enable_thinking": thinking}


class OpenAIToolClient:
    def __init__(self, settings: ExtLLMSettings, *, thinking: bool) -> None:
        if not settings.enabled:
            raise ValueError("EXT_LLM_BASE_URL·EXT_LLM_MODEL이 비어 있다")
        self._settings = settings
        self.chat_template_kwargs = merge_chat_template_kwargs(settings.extra_body, thinking=thinking)

    def payload(self, system: str, question: str, tools: Sequence[dict[str, Any]]) -> dict[str, Any]:
        return {
            "model": self._settings.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": question}],
            "tools": list(tools),
            "tool_choice": "auto",
            "temperature": self._settings.temperature,
            **self._settings.extra_body,
            # 마지막에 둬서 extra_body가 덮지 못하게 한다. 이 키를 모르는 서버는 무시한다
            "chat_template_kwargs": self.chat_template_kwargs,
        }

    def plan(self, system: str, question: str, tools: Sequence[dict[str, Any]]) -> Prediction:
        body = json.dumps(self.payload(system, question, tools), ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self._settings.api_key:
            headers["Authorization"] = f"Bearer {self._settings.api_key}"
        request = urllib.request.Request(
            f"{self._settings.base_url}/chat/completions", data=body, headers=headers, method="POST"
        )
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=self._settings.timeout_s) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            return Prediction((), time.perf_counter() - started, "error", f"{type(error).__name__}: {error}")
        latency = time.perf_counter() - started
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            return Prediction((), latency, "error", "응답에 choices[0].message가 없다")
        calls, source = parse_message(message)
        return Prediction(calls, latency, source, None, message.get("content") or "")
