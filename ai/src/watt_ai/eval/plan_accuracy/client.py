"""OpenAI 호환 `/chat/completions` 도구 호출. Ollama·vLLM(GPU)·furiosa-llm(RNGD)을 같은 코드로 부른다.

응답의 `message.tool_calls`를 읽는다. 서버 파서가 도구 호출을 못 읽어 본문에 호출이 남은 경우는 모델 프로필의
호출 형식(`call_format`, 예: hermes `<tool_call>…</tool_call>`)으로 본문에서 찾고 `parse_source="content"`로 표시한다
(서빙 설정 문제를 따로 셀 수 있게). 요청의 `chat_template_kwargs`도 프로필에서 정한다(학습 렌더링과 같은 값).
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from typing import Any, Protocol

from watt_ai.ext.config import ExtLLMSettings
from watt_ai.ext.finetune.callformat import CALL_FORMATS, CallFormat
from watt_ai.ext.finetune.profile import ModelProfile, load_profile

from .types import PlannedCall, Prediction


class PlanClient(Protocol):
    def plan(self, system: str, question: str, tools: Sequence[dict[str, Any]]) -> Prediction: ...


def _arguments(raw: Any) -> dict[str, Any]:
    value = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(value, dict):
        raise ValueError("arguments가 객체가 아니다")
    return value


def parse_message(
    message: dict[str, Any], call_format: CallFormat = CALL_FORMATS["hermes"]
) -> tuple[tuple[PlannedCall, ...], str]:
    """(호출들, parse_source). JSON이 깨졌으면 ((), "invalid")."""
    tool_calls = message.get("tool_calls") or []
    content = message.get("content") or ""
    try:
        if tool_calls:
            calls = tuple(
                PlannedCall(c["function"]["name"], _arguments(c["function"].get("arguments") or {})) for c in tool_calls
            )
            return calls, "tool_calls"
        parsed = call_format.parse(content)
        if parsed:
            return tuple(PlannedCall(name, arguments) for name, arguments in parsed), "content"
    except (ValueError, KeyError, TypeError):
        return (), "invalid"
    return (), "none"


def merge_chat_template_kwargs(
    extra_body: dict[str, Any], *, thinking: bool, profile: ModelProfile | None = None
) -> dict[str, Any]:
    """요청마다 보낼 chat_template_kwargs. 프로필 값(thinking 키는 학습 데이터 summary.json render.thinking)으로 고정한다.

    EXT_LLM_EXTRA_BODY의 chat_template_kwargs 다른 키는 살리고, 프로필 값과 다르면 멈춘다
    (학습과 다른 thinking·템플릿 설정으로 잰 결과가 조용히 섞이지 않게).
    """
    fixed = (profile or load_profile()).chat_template_kwargs(thinking=thinking)
    extra = extra_body.get("chat_template_kwargs") or {}
    if not isinstance(extra, dict):
        raise ValueError("EXT_LLM_EXTRA_BODY의 chat_template_kwargs는 객체여야 한다")
    for key, value in fixed.items():
        if key in extra and extra[key] != value and not (isinstance(value, bool) and bool(extra[key]) == value):
            raise ValueError(f"EXT_LLM_EXTRA_BODY의 {key}={extra[key]}가 학습 데이터 값 {value}와 다르다")
    return {**extra, **fixed}


class OpenAIToolClient:
    def __init__(self, settings: ExtLLMSettings, *, thinking: bool, profile: ModelProfile | None = None) -> None:
        if not settings.enabled:
            raise ValueError("EXT_LLM_BASE_URL·EXT_LLM_MODEL이 비어 있다")
        self._settings = settings
        self.profile = profile or load_profile()
        self._call_format = CALL_FORMATS[self.profile.render.call_format]
        self.chat_template_kwargs = merge_chat_template_kwargs(
            settings.extra_body, thinking=thinking, profile=self.profile
        )

    def payload(self, system: str, question: str, tools: Sequence[dict[str, Any]]) -> dict[str, Any]:
        return {
            "model": self._settings.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": question}],
            "tools": list(tools),
            "tool_choice": "auto",
            "temperature": self._settings.temperature,
            **self._settings.extra_body,
            # 마지막에 둬서 extra_body가 덮지 못하게 한다. 이 키를 모르는 서버는 무시한다. 보낼 값이 없으면 키를 뺀다
            **({"chat_template_kwargs": self.chat_template_kwargs} if self.chat_template_kwargs else {}),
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
        calls, source = parse_message(message, self._call_format)
        return Prediction(calls, latency, source, None, message.get("content") or "")
