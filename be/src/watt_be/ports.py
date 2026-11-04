"""ai 영역과의 경계. 백엔드는 이 인터페이스로만 질의응답을 부른다.

- InProcessAgent: 같은 프로세스에서 watt_ai.core 를 부른다(LLM_* 가 있으면 core 의 LLM 계획기, 없으면 규칙 기반).
- ExtAgent: 확장 LLM 계획기(watt_ai.ext.devcore) + core.pipeline. 1단계 계획이 실패하면 InProcessAgent 로 답한다.
두 구현 모두 ask 뒤 run_log 에 core 추적 기록(계획·도구 호출, tool_trace.py)과 처리 단계 시간(timing_ms: 계획 LLM 시간 +
core 가 잰 도구·응답·검증)을 남긴다.
검증로그(L3) 도구 호출 표·처리 단계가 이것을 쓴다.
ai 를 별도 서비스로 떼어내면 같은 인터페이스의 HTTP 어댑터만 추가하면 된다(라우터·화면은 그대로).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from . import tool_trace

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


_STAGES = ("tools", "compose", "validate")  # core 추적 기록 timing_ms(watt_ai.core.stage_timing)의 칸


def timing(plan_ms: int | None, trace: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """run_log 에 더할 화면(L3) 처리 단계 4칸. 계획은 계획 LLM 시간, 나머지 세 칸은 core 추적 기록의 `timing_ms`.

    잰 적 없는 칸은 None 이다(화면 "—", 0초로 채우지 않는다). 네 칸이 모두 None 이면 칸을 두지 않아 화면이 "단계 기록 없음"을 띄운다.
    """
    stages = (trace or {}).get("timing_ms") or {}
    cells = {"plan": plan_ms} | {name: stages.get(name) for name in _STAGES}
    if all(value is None for value in cells.values()):
        return {}
    return {"timing_ms": cells}


class InProcessAgent:
    """watt_ai.core 를 같은 프로세스에서 호출한다."""

    run_log: dict[str, Any] | None = None

    def ask(self, query_id: str, question: str) -> dict[str, Any]:
        from watt_ai.core.cli import AnswerError, answer_run

        try:
            run = answer_run(query_id, question)
        except AnswerError as exc:
            # 답을 못 냈어도 어디까지 계획·호출했는지, 계획 LLM 에 쓴 시간을 남긴다
            self.run_log = tool_trace.run_log(exc.trace) | timing(exc.llm_latency_ms, exc.trace)
            raise AgentFailure(exc.code, exc.message) from exc
        self.run_log = tool_trace.run_log(run.trace) | timing(run.llm_latency_ms, run.trace)
        return dict(run.answer)


# 규칙 해석기로 넘기는 1단계 계획 실패(DEC-20261027-03 "예비 경로 발동 조건"):
# 접속 실패·시간 초과(llm_error), 형식 불량·빈 계획(no_calls), 재계획 1회 뒤에도 도구 오류(tool_error).
# not_implemented 도구 오류는 바로 차단이어야 하지만 지금 도구는 모두 구현돼 있어 생기지 않는다(테스트가 지킨다).
# 06 스키마·숫자 추적 실패(schema_invalid·not_traceable)는 계획 문제가 아니라 넘기지 않는다.
FALLBACK_CODES = frozenset({"llm_error", "no_calls", "tool_error"})


class ExtAgent:
    """확장 LLM 이 도구 계획을 내고 실행·판정·조립·검증은 core.pipeline 이 한다(답 모양은 규칙 기반과 같다).

    요청마다 새로 만든다(계획기가 시도별 응답을 들고 있다). 제공 데이터는 load_frames 가 한 번만 읽는다.
    FALLBACK_CODES 면 fallback(규칙 기반, 문항당 1회)으로 답하고 run_log 에 계획 출처 rules 와 이유를 남긴다.
    규칙 기반도 실패하면 그 AgentFailure 가 그대로 나간다(차단).
    """

    def __init__(self, settings: ExtLLMSettings, prompt_version: str = "", fallback: AgentPort | None = None) -> None:
        self._settings = settings
        self._prompt_version = prompt_version  # 비우면 devcore 기본(plan_v2)
        self._fallback = fallback or InProcessAgent()
        self.run_log: dict[str, Any] | None = None

    def ask(self, query_id: str, question: str) -> dict[str, Any]:
        from watt_ai.core.config import llm_settings
        from watt_ai.core.service import composer_for
        from watt_ai.ext.devcore.run import ask, build_planner
        from watt_data.query.frames import load_frames

        frames = load_frames()
        planner = build_planner(frames, self._settings, self._prompt_version or None)
        # 답 요약 서술은 InProcessAgent(answer_run)와 같은 설정을 쓴다: LLM_COMPOSER_MODEL이 비면 템플릿
        item = ask(query_id, question, planner, frames, composer=composer_for(llm_settings()))
        attempts = item["attempts"]
        self.run_log = {
            "planner": "llm",
            "prompt_version": planner.prompt_version,
            "replans": item.get("replans"),
            "attempts": attempts,
            "tool_errors": item.get("tool_errors"),
        }
        # LLM 응답 기록이 없으면(접속 전 실패 등) 계획 시간 칸을 0 이 아니라 비워 둔다
        plan_ms = sum(a["latency_ms"] for a in attempts) if attempts else None
        self.run_log |= timing(plan_ms, item.get("trace"))
        self.run_log |= tool_trace.run_log(item.get("trace"))
        code = item["error_code"]
        if code in FALLBACK_CODES:
            self.run_log |= {"planner": "rules", "fallback": {"error_code": code, "error": item["error"]}}
            try:
                return self._fallback.ask(query_id, question)
            finally:  # 답에 쓰인 것은 규칙 기반 계획이라 도구 호출 표를 그쪽 기록으로 바꾼다(LLM 시도는 attempts 에 남음)
                fallback_log = run_log_of(self._fallback) or {}
                self.run_log |= {k: fallback_log[k] for k in ("plans", "tool_calls") if k in fallback_log}
                # 대체 경로도 core LLM 계획기를 불렀으면 그 시간까지 계획 시간에 더한다.
                # 도구·응답·검증 칸은 답을 만든 쪽(대체 경로) 값으로 바꾼다
                fallback_timing = fallback_log.get("timing_ms") or {}
                fallback_ms = fallback_timing.get("plan")
                total_ms = plan_ms if fallback_ms is None else (plan_ms or 0) + fallback_ms
                self.run_log.pop("timing_ms", None)
                self.run_log |= timing(total_ms, {"timing_ms": fallback_timing})
        if code:
            raise AgentFailure(code, item["error"])
        return item["answer"]
