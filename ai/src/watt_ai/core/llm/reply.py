"""OpenAI 호환 응답 `message` → 도구 호출 목록. 순수 함수만 둔다(네트워크는 `client.py`).

응답의 `message.tool_calls`를 먼저 읽는다. 서버 파서가 호출을 못 읽어 본문에 `<tool_call>{…}</tool_call>`이
남은 경우는 본문에서 찾고 `source="content"`로 표시한다(서빙 설정 문제를 따로 셀 수 있게).
형식이 깨졌으면 `MalformedReply`를 낸다 — 호출하는 쪽이 DEC-20261027-03 "형식 불량"으로 처리한다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal

ReplySource = Literal["tool_calls", "content", "none"]

_TOOL_CALL = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL)
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


class MalformedReply(ValueError):
    """응답이 OpenAI 호환 형식이 아니거나 도구 호출 인자를 읽을 수 없다."""


@dataclass(frozen=True)
class RawCall:
    """LLM이 낸 호출 하나(검사 전). 인자 검사는 `watt_data.query.registry`가 한다."""

    name: str
    arguments: Mapping[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "arguments", MappingProxyType(dict(self.arguments)))


@dataclass(frozen=True)
class ToolCallReply:
    """`calls`가 비면 빈 계획이다. `reasoning_chars`가 0이어야 thinking이 꺼진 것(P1-I01 확인용)."""

    calls: tuple[RawCall, ...]
    source: ReplySource
    model: str
    latency_s: float
    content: str = ""
    reasoning_chars: int = 0


def parse_response(data: Any, model: str, latency_s: float) -> ToolCallReply:
    """응답 본문 JSON 전체 → `ToolCallReply`."""
    try:
        message = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as error:
        raise MalformedReply("응답에 choices[0].message가 없다") from error
    if not isinstance(message, Mapping):
        raise MalformedReply("choices[0].message가 객체가 아니다")
    return parse_message(message, model, latency_s)


def parse_message(message: Mapping[str, Any], model: str, latency_s: float = 0.0) -> ToolCallReply:
    content = message.get("content") or ""
    if not isinstance(content, str):
        raise MalformedReply("content가 문자열이 아니다")
    reasoning = len(message.get("reasoning") or message.get("reasoning_content") or "")
    calls, source = _calls(message.get("tool_calls"), content)
    return ToolCallReply(calls, source, model, latency_s, content, reasoning)


def _calls(tool_calls: Any, content: str) -> tuple[tuple[RawCall, ...], ReplySource]:
    try:
        if tool_calls:
            return tuple(_from_tool_call(c) for c in tool_calls), "tool_calls"
        bodies = _TOOL_CALL.findall(_THINK.sub("", content))
        if bodies:
            return tuple(_from_content(json.loads(body)) for body in bodies), "content"
    except (ValueError, KeyError, TypeError) as error:
        raise MalformedReply(f"도구 호출을 읽을 수 없다 — {type(error).__name__}: {error}") from error
    return (), "none"


def _from_tool_call(raw: Any) -> RawCall:
    function = raw["function"]
    return RawCall(_name(function["name"]), _arguments(function.get("arguments")))


def _from_content(raw: Any) -> RawCall:
    return RawCall(_name(raw["name"]), _arguments(raw.get("arguments", raw.get("parameters"))))


def _name(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("도구 이름이 비었거나 문자열이 아니다")
    return value


def _arguments(raw: Any) -> dict[str, Any]:
    value = json.loads(raw) if isinstance(raw, str) and raw.strip() else (raw or {})
    if not isinstance(value, dict):
        raise ValueError("arguments가 JSON 객체가 아니다")
    return value
