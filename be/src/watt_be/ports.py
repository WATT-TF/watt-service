"""ai 영역과의 경계. 백엔드는 이 인터페이스로만 질의응답을 부른다.

- InProcessAgent: 같은 프로세스에서 watt_ai.core 규칙 기반 해석기를 부른다(LLM 없음, meta.model=none).
- ExtAgent: 확장 LLM 계획기(watt_ai.ext.devcore) + core.pipeline. 확장 LLM 에 닿지 못하면 InProcessAgent 로 답한다.
ai 를 별도 서비스로 떼어내면 같은 인터페이스의 HTTP 어댑터만 추가하면 된다(라우터·화면은 그대로).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from watt_ai.ext.config import ExtLLMSettings


@dataclass(frozen=True)
class AgentFailure(Exception):
    """답을 만들지 못함. code 는 run_batch 오류 코드(not_implemented·other_error·schema_invalid)이거나
    ExtAgent 의 core.pipeline 오류 코드(tool_error·no_calls·not_traceable)다."""

    code: str
    message: str


class AgentPort(Protocol):
    def ask(self, query_id: str, question: str) -> dict[str, Any]:
        """06 스키마를 통과한 답(dict)을 돌려주거나 AgentFailure 를 던진다.

        구현은 ask 뒤에 `run_log`(dict, 시도별 기록)를 둘 수 있다. 라우터는 run_log_of 로 읽어 qa_history.run_log 에 더한다.
        """
        ...


def run_log_of(agent: AgentPort) -> dict[str, Any] | None:
    return getattr(agent, "run_log", None)


class InProcessAgent:
    """watt_ai.core 를 같은 프로세스에서 호출한다."""

    run_log: dict[str, Any] | None = None

    def ask(self, query_id: str, question: str) -> dict[str, Any]:
        from watt_ai.core.cli import AnswerError, answer

        try:
            return dict(answer(query_id, question))
        except AnswerError as exc:
            raise AgentFailure(exc.code, exc.message) from exc


class ExtAgent:
    """확장 LLM 이 도구 계획을 내고 실행·판정·조립·검증은 core.pipeline 이 한다(답 모양은 규칙 기반과 같다).

    요청마다 새로 만든다(계획기가 시도별 응답을 들고 있다). 제공 데이터는 load_frames 가 한 번만 읽는다.
    확장 LLM 접속 실패·시간 초과(llm_error)면 fallback(규칙 기반)으로 답하고 run_log.fallback 에 이유를 남긴다.
    계획·도구 오류는 넘기지 않고 AgentFailure 로 낸다(모델 문제를 규칙 기반 답으로 가리지 않게).
    """

    def __init__(self, settings: ExtLLMSettings, prompt_version: str = "", fallback: AgentPort | None = None) -> None:
        self._settings = settings
        self._prompt_version = prompt_version  # 비우면 devcore 기본(plan_v0)
        self._fallback = fallback or InProcessAgent()
        self.run_log: dict[str, Any] | None = None

    def ask(self, query_id: str, question: str) -> dict[str, Any]:
        from watt_ai.ext.devcore.run import ask, build_planner
        from watt_data.query.frames import load_frames

        frames = load_frames()
        planner = build_planner(frames, self._settings, self._prompt_version or None)
        item = ask(query_id, question, planner, frames)
        attempts = item["attempts"]
        self.run_log = {
            "planner": "llm",
            "prompt_version": planner.prompt_version,
            "replans": item.get("replans"),
            "attempts": attempts,
            "tool_errors": item.get("tool_errors"),
            "timing_ms": {"total": item["latency_ms"], "llm": sum(a["latency_ms"] for a in attempts)},
        }
        code = item["error_code"]
        if code == "llm_error":
            self.run_log |= {"planner": "rule", "fallback": {"error_code": code, "error": item["error"]}}
            return self._fallback.ask(query_id, question)
        if code:
            raise AgentFailure(code, item["error"])
        return item["answer"]
