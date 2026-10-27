"""ai 영역과의 경계. 백엔드는 이 인터페이스로만 질의응답을 부른다.

지금은 같은 프로세스에서 watt_ai.core 를 부르는 InProcessAgent 를 쓴다.
ai 를 별도 서비스로 떼어내면 같은 인터페이스의 HTTP 어댑터만 추가하면 된다(라우터·화면은 그대로).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class AgentFailure(Exception):
    """답을 만들지 못함. code 는 run_batch 오류 코드와 같다(not_implemented·other_error·schema_invalid)."""

    code: str
    message: str


class AgentPort(Protocol):
    def ask(self, query_id: str, question: str) -> dict[str, Any]:
        """06 스키마를 통과한 답(dict)을 돌려주거나 AgentFailure 를 던진다."""
        ...


class InProcessAgent:
    """watt_ai.core 를 같은 프로세스에서 호출한다."""

    def ask(self, query_id: str, question: str) -> dict[str, Any]:
        from watt_ai.core.cli import AnswerError, answer

        try:
            return dict(answer(query_id, question))
        except AnswerError as exc:
            raise AgentFailure(exc.code, exc.message) from exc
