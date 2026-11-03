"""OpenAI 호환 `/chat/completions` 도구 호출 클라이언트. Ollama·vLLM·furiosa-llm(RNGD)을 같은 코드로 부른다.

접속정보(주소·모델·키·temperature·시간 제한)는 `config.llm_settings()`에서만 받는다(과제 규칙 6).
모델은 역할로 고른다: `OpenAIChatClient(settings, role="tool")` → `settings.model_for("tool")`.

실패는 예외 하나(`LLMError`)로 내고 `reason`으로 구별한다. 호출하는 쪽(계획기)은 이 값을
DEC-20261027-03 "예비 경로 발동 조건"의 `fallback_reason`으로 그대로 쓴다.

    connection     접속 실패(연결 거부·주소 해석 실패·HTTP 오류 응답)
    timeout        시간 초과(연결·응답 읽기 중 어느 쪽이든)
    bad_response   응답 형식 불량(JSON 아님, choices[0].message 없음, 도구 호출 인자를 읽을 수 없음)

빈 계획(도구 호출 0개)은 오류가 아니다 — `ToolCallReply.calls`가 비어 있고, 판단은 계획기가 한다.
공급자를 바꾸려면 `ChatClient`를 만족하는 어댑터를 하나 더 둔다.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from ..config import LLMSettings
from .reply import MalformedReply, ToolCallReply, parse_response

FailureReason = Literal["connection", "timeout", "bad_response"]
Role = Literal["tool", "composer", "verifier"]

_ERROR_BODY_CHARS = 200  # HTTP 오류 본문은 앞부분만 남긴다(로그 크기)


class LLMError(Exception):
    """LLM 호출 실패. 계획을 낼 수 없다."""

    def __init__(self, reason: FailureReason, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.reason: FailureReason = reason
        self.status = status  # HTTP 오류 응답일 때 상태 코드

    def __str__(self) -> str:
        return f"{self.reason}: {self.args[0]}"


class ChatClient(Protocol):
    """계획기가 의존하는 경계. 테스트에서는 가짜 구현으로 바꾼다."""

    @property
    def model(self) -> str: ...

    def complete(
        self,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
        *,
        timeout_s: float | None = None,
    ) -> ToolCallReply: ...


@dataclass(frozen=True)
class OpenAIChatClient:
    settings: LLMSettings
    role: Role = "tool"

    def __post_init__(self) -> None:
        if not self.settings.enabled:
            raise ValueError("LLM_BASE_URL·LLM_MODEL이 비어 있다")

    @property
    def model(self) -> str:
        return self.settings.model_for(self.role)

    def payload(self, messages: Sequence[Mapping[str, Any]], tools: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """요청 본문. temperature는 매 요청 보낸다(서버 기본값에 맡기지 않는다, DEC-20261027-03 #2 후속)."""
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [dict(m) for m in messages],
            "temperature": self.settings.temperature,
            "stream": False,
        }
        if tools:
            body["tools"] = [dict(t) for t in tools]
            body["tool_choice"] = "auto"
        return body

    def effective_timeout(self, timeout_s: float | None) -> float:
        """min(`LLM_TIMEOUT_S`, 남은 시간) — DEC-20261031-01 결정 4."""
        limit = self.settings.timeout_s
        return limit if timeout_s is None else min(limit, timeout_s)

    def complete(
        self,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
        *,
        timeout_s: float | None = None,
    ) -> ToolCallReply:
        timeout = self.effective_timeout(timeout_s)
        if timeout <= 0:
            raise LLMError("timeout", "남은 시간이 없어 호출하지 않았다")
        request = self._request(self.payload(messages, tools))
        started = time.perf_counter()
        raw = _send(request, timeout)
        latency = time.perf_counter() - started
        try:
            data = json.loads(raw.decode("utf-8"))
            return parse_response(data, self.model, latency)
        except (UnicodeDecodeError, ValueError) as error:  # MalformedReply·JSONDecodeError 포함
            detail = str(error) if isinstance(error, MalformedReply) else f"응답이 JSON이 아니다 — {error}"
            raise LLMError("bad_response", detail) from error

    def _request(self, body: Mapping[str, Any]) -> urllib.request.Request:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.settings.api_key:
            headers["Authorization"] = f"Bearer {self.settings.api_key}"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        return urllib.request.Request(
            f"{self.settings.base_url}/chat/completions", data=data, headers=headers, method="POST"
        )


def _send(request: urllib.request.Request, timeout: float) -> bytes:
    """요청을 보내고 본문을 읽는다. 네트워크 예외를 `LLMError`로 바꾼다(키·주소는 메시지에 넣지 않는다)."""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        body = _error_body(error)
        raise LLMError("connection", f"HTTP {error.code} {body}".strip(), status=error.code) from error
    except urllib.error.URLError as error:
        if _is_timeout(error.reason):
            raise LLMError("timeout", f"{timeout:g}초 안에 응답이 없다") from error
        raise LLMError("connection", f"접속 실패 — {type(error.reason).__name__}") from error
    except TimeoutError as error:
        raise LLMError("timeout", f"{timeout:g}초 안에 응답이 없다") from error
    except (ConnectionError, OSError) as error:  # 읽는 도중 끊김 등
        raise LLMError("connection", f"접속 실패 — {type(error).__name__}") from error


def _is_timeout(reason: object) -> bool:
    return isinstance(reason, TimeoutError) or "timed out" in str(reason)


def _error_body(error: urllib.error.HTTPError) -> str:
    try:
        return error.read().decode("utf-8", "replace")[:_ERROR_BODY_CHARS]
    except OSError:
        return ""
