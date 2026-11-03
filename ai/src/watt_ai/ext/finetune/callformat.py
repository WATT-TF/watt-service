"""도구 호출 텍스트 형식(서빙 `--tool-call-parser`가 읽는 형식): 정답 렌더링과 본문 대체 파싱.

학습 정답(completion)은 서빙 파서가 읽는 문자열과 같아야 한다. 평가 lenient 기준은 서버 파서가 놓친 호출을
본문(content)에서 같은 형식으로 다시 찾는다. 새 형식 = 클래스 하나 + `CALL_FORMATS` 등록 한 줄.

parse: 본문에 이 형식의 호출이 없으면 None, 있는데 깨졌으면 ValueError.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any, Protocol

Parsed = list[tuple[str, dict[str, Any]]]


class CallLike(Protocol):
    name: str
    arguments: dict[str, Any]


class CallFormat(Protocol):
    def render(self, calls: Sequence[CallLike]) -> str: ...
    def parse(self, content: str) -> Parsed | None: ...


def tojson(value: Any) -> str:
    """HF 채팅 템플릿의 `tojson` 필터와 같은 직렬화(키 순서 유지, 비ASCII 그대로)."""
    return json.dumps(value, ensure_ascii=False)


def _arguments(raw: Any) -> dict[str, Any]:
    value = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(value, dict):
        raise ValueError("arguments가 객체가 아니다")
    return value


_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


class Hermes:
    """Qwen3·EXAONE 4.0: `<tool_call>\\n{"name": …, "arguments": …}\\n</tool_call>`, 여러 개는 줄바꿈으로 잇는다."""

    _BLOCK = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL)

    def render(self, calls: Sequence[CallLike]) -> str:
        return "\n".join(
            '<tool_call>\n{"name": "' + c.name + '", "arguments": ' + tojson(c.arguments) + "}\n</tool_call>"
            for c in calls
        )

    def parse(self, content: str) -> Parsed | None:
        bodies = self._BLOCK.findall(_THINK.sub("", content))
        if not bodies:
            return None
        try:
            return [(p["name"], _arguments(p.get("arguments") or {})) for p in map(json.loads, bodies)]
        except (KeyError, TypeError) as error:
            raise ValueError(str(error)) from error


class Llama3Json:
    """Llama 3.1: 본문 전체가 `{"name": …, "parameters": …}` 하나. 템플릿은 호출 1개만 표현한다."""

    def render(self, calls: Sequence[CallLike]) -> str:
        if len(calls) != 1:
            raise ValueError("llama3_json은 응답 하나에 호출 1개만 렌더링한다")
        c = calls[0]
        return '{"name": "' + c.name + '", "parameters": ' + tojson(c.arguments) + "}"

    def parse(self, content: str) -> Parsed | None:
        text = content.strip().removeprefix("<|python_tag|>").strip()
        if not text.startswith("{") or '"name"' not in text:
            return None
        objects = [json.loads(part) for part in text.split(";")] if ";" in text else [json.loads(text)]
        try:
            return [(o["name"], _arguments(o.get("parameters", o.get("arguments")) or {})) for o in objects]
        except (KeyError, TypeError) as error:
            raise ValueError(str(error)) from error


class Granite:
    """Granite 3.x: `<|tool_call|>` 뒤에 `[{"name": …, "arguments": …}, …]` JSON 목록."""

    _TAG = "<|tool_call|>"

    def render(self, calls: Sequence[CallLike]) -> str:
        return self._TAG + tojson([{"name": c.name, "arguments": c.arguments} for c in calls])

    def parse(self, content: str) -> Parsed | None:
        if self._TAG not in content:
            return None
        value = json.loads(content.split(self._TAG, 1)[1].strip())
        try:
            return [(o["name"], _arguments(o.get("arguments") or {})) for o in value]
        except (KeyError, TypeError) as error:
            raise ValueError(str(error)) from error


class Mistral(Granite):
    """Mistral(Nemo 등): `[TOOL_CALLS]` 뒤에 `[{"name": …, "arguments": …}, …]` JSON 목록. 호출 id는 쓰지 않는다
    (vLLM mistral 파서는 name·arguments만 읽고 id를 직접 만든다)."""

    _TAG = "[TOOL_CALLS]"


class Gemma4:
    """Gemma 4: `<|tool_call>call:이름{키:값,…}<tool_call|>`. 문자열은 `<|"|>`로 감싸고 숫자·불리언은 그대로."""

    _OPEN, _CLOSE, _Q = "<|tool_call>", "<tool_call|>", '<|"|>'
    _BLOCK = re.compile(re.escape(_OPEN) + r"call:([\w.-]+)(\{.*?\})" + re.escape(_CLOSE), re.DOTALL)

    def _value(self, value: Any) -> str:
        if isinstance(value, str):
            return self._Q + value + self._Q
        if isinstance(value, dict):
            return (
                "{" + ",".join(f"{k}:{self._value(v)}" for k, v in sorted(value.items())) + "}"
            )  # 공식 템플릿의 dictsort와 같은 순서
        if isinstance(value, list | tuple):
            return "[" + ",".join(self._value(v) for v in value) + "]"
        return json.dumps(value)

    def render(self, calls: Sequence[CallLike]) -> str:
        return "".join(f"{self._OPEN}call:{c.name}{self._value(c.arguments)}{self._CLOSE}" for c in calls)

    def parse(self, content: str) -> Parsed | None:
        blocks = self._BLOCK.findall(content)
        if not blocks:
            return None
        return [(name, _arguments(_GemmaReader(body, self._Q).read())) for name, body in blocks]


class _GemmaReader:
    """Gemma 4 인자 문자열 → 파이썬 값(재귀 하강)."""

    def __init__(self, text: str, quote: str) -> None:
        self.text, self.q, self.i = text, quote, 0

    def read(self) -> Any:
        value = self._value()
        if self.i != len(self.text):
            raise ValueError(f"인자 끝 뒤에 남은 문자: {self.text[self.i :]!r}")
        return value

    def _value(self) -> Any:
        t = self.text
        if t.startswith(self.q, self.i):
            end = t.find(self.q, self.i + len(self.q))
            if end < 0:
                raise ValueError("닫히지 않은 문자열")
            value, self.i = t[self.i + len(self.q) : end], end + len(self.q)
            return value
        if t.startswith("{", self.i):
            return self._items("}", keyed=True)
        if t.startswith("[", self.i):
            return self._items("]", keyed=False)
        match = re.compile(r"[^,\]}]+").match(t, self.i)
        if not match:
            raise ValueError(f"값이 없다: {t[self.i :]!r}")
        self.i = match.end()
        return json.loads(match.group())

    def _items(self, close: str, *, keyed: bool) -> Any:
        self.i += 1
        result: Any = {} if keyed else []
        while not self.text.startswith(close, self.i):
            if keyed:
                colon = self.text.find(":", self.i)
                if colon < 0:
                    raise ValueError("키 뒤에 ':'가 없다")
                key, self.i = self.text[self.i : colon], colon + 1
                result[key] = self._value()
            else:
                result.append(self._value())
            if self.text.startswith(",", self.i):
                self.i += 1
            elif not self.text.startswith(close, self.i):
                raise ValueError(f"'{close}' 또는 ','가 와야 한다: {self.text[self.i :]!r}")
        self.i += 1
        return result


CALL_FORMATS: dict[str, CallFormat] = {
    "hermes": Hermes(),
    "llama3_json": Llama3Json(),
    "granite": Granite(),
    "mistral": Mistral(),
    "gemma4": Gemma4(),
}
