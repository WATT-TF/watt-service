"""채점 경로 조립: 제공 데이터·계획기(LLM 주 경로 + 규칙 예비 경로)·인자 검증을 묶어 질문 하나에 답 하나를 만든다.

`answer(query_id, question)`이 진입점이다(백엔드 `InProcessAgent`). `cli`는 추적 로그 재료까지 받는 `answer_run`을 쓴다.
파일을 쓰지 않는다.
실패는 `AnswerError`로 내고 `exit_code`·`code`는 run_batch 종료 코드·stderr JSON 계약을 따른다.

    3 not_implemented        구현되지 않은 도구 호출(바로 차단)
    5 schema_invalid 등      06 스키마·숫자 추적·caveat 일관성 실패, "N기" 설비 누락(재계획 없이 차단)
    6 tool_error_exhausted   재계획·예비 경로 뒤에도 도구 오류(또는 대신하지 못한 오류 호출)가 남음
    7 other_error            예상하지 못한 예외
    8 no_calls               실패한 호출 없이 계획이 빔

LLM 설정(`LLM_BASE_URL`·`LLM_MODEL`)이 비면 주 계획기는 접속 실패(`connection`)로 끝나고 예비 경로로 간다.
요약 서술 LLM은 `LLM_COMPOSER_MODEL`을 지정했을 때만 쓴다(확장용 구성). 비면 템플릿 요약이다(채점용 구성).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from watt_data.query.frames import Frames, load_frames
from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START

from .block_reason import INTERNAL_ERROR, SCOPE_INCOMPLETE, BlockReason, describe
from .composer import Composer, LLMComposer
from .config import LLMSettings, llm_settings
from .count_check import CountCheck
from .followup import RuleFollow
from .hints import build_aliases, outside, parse_period, resolve_scope
from .llm.client import OpenAIChatClient
from .pipeline import PipelineError, PipelineRun, run
from .planning import Plan, PlannedCall, Planner, RankedCall, ToolFeedback
from .planning.arg_check import HintCheck
from .planning.follow_rules import can_follow, follow_calls
from .planning.llm import LLMPlanner, PlanUnavailable
from .planning.metric_cover import question_metrics, uncalled_metrics
from .planning.plan_repair import PlanRepair
from .planning.rules_plan import RulesPlanner
from .planning.timed import TimedPlanner
from .planning.tool_defs import tool_definitions
from .prompts import FacilityRow, plan_prompt

EXIT_CODES = {
    "not_implemented": 3,
    "schema_invalid": 5,
    "not_traceable": 5,
    "caveats_invalid": 5,
    SCOPE_INCOMPLETE: 5,
    "tool_error": 6,
    "plan_unavailable": 7,
    "no_calls": 8,
}
ERROR_CODES = {"tool_error": "tool_error_exhausted"}  # 나머지는 흐름의 코드 그대로
OTHER_ERROR = ("other_error", 7)


class AnswerError(Exception):
    """답을 만들지 못함. code·exit_code 는 run_batch 의 stderr JSON·종료 코드 계약과 같다. `trace`는 추적 로그 재료."""

    def __init__(
        self,
        code: str,
        message: str,
        classification: str | None,
        exit_code: int,
        trace: dict[str, Any] | None = None,
        block_reason: BlockReason | None = None,
    ) -> None:
        super().__init__(message)
        self.code, self.message, self.classification, self.exit_code = code, message, classification, exit_code
        self.trace = trace
        self.block_reason = block_reason
        self.llm_latency_ms: int | None = None


@dataclass(frozen=True)
class AnswerRun:
    """답 + 추적 로그 재료. `llm_latency_ms`: 계획 LLM 호출 시간 합, LLM을 부르지 않았으면 None."""

    answer: dict[str, Any]
    trace: dict[str, Any]
    llm_latency_ms: int | None


class UnconfiguredPlanner:
    """LLM 설정이 비었을 때의 주 계획기. 항상 접속 실패로 끝나 예비 경로로 넘긴다."""

    def plan(self, question: str, feedback: tuple[ToolFeedback, ...] = ()) -> Plan:
        raise PlanUnavailable("connection", "LLM_BASE_URL·LLM_MODEL이 비어 있다")


def classify(question: str, status: str | None = None) -> str:
    """stderr `classification` 표시용(답을 정하는 데 쓰지 않는다): out_of_scope · in_scope · ambiguous."""
    if status == "refused":
        return "out_of_scope"
    period = parse_period(question)
    if period.start is None or period.end is None:
        return "ambiguous"
    return "out_of_scope" if outside(period.start, period.end, SUPPORTED_START, SUPPORTED_END) else "in_scope"


def facility_rows(frames: Frames) -> list[FacilityRow]:
    """프롬프트 설비 표. 데이터 기간이 없는 설비는 뺀다(학습 데이터 `ext.finetune.vocab`과 같은 기준)."""
    periods = frames.facility_periods
    return [
        FacilityRow(f.facility_id, f.name, f.project_name, f.headquarters, f.install_type, *periods[f.facility_id])
        for f in frames.facilities
        if f.facility_id in periods
    ]


def missing_metrics(question: str, plan: Plan) -> tuple[str, ...]:
    """질문이 말한 지표 중 계획이 다루지 않은 것(후속 계획 후보를 가른다)."""
    return uncalled_metrics(question_metrics(question), plan.calls)


def rule_follow(frames: Frames) -> RuleFollow:
    """규칙 후속 호출. 설비 인자는 질문에서 읽는다: 전체면 생략, 아니면 본부 이름과 지명한 설비를 함께 넣는다("N기"는 설비 ID)."""
    aliases = build_aliases(frames.master)

    def build(question: str, ranked: Sequence[RankedCall], labels: Sequence[str]) -> tuple[PlannedCall, ...]:
        if not can_follow(question, ranked):
            return ()
        scope = resolve_scope(question, aliases)
        named = () if scope.everything else (*scope.groups, *scope.named)
        return follow_calls(ranked, labels, {"facility_ids": list(named)} if named else {})

    return build


def llm_planner(frames: Frames, settings: LLMSettings) -> Planner:
    if not settings.enabled:
        return UnconfiguredPlanner()
    prompt = plan_prompt(facility_rows(frames), (SUPPORTED_START, SUPPORTED_END))
    return LLMPlanner(OpenAIChatClient(settings, role="tool"), prompt, tool_definitions())


def composer_for(settings: LLMSettings) -> Composer | None:
    """`LLM_COMPOSER_MODEL`이 비면 None(템플릿). 기본 모델로 대신하지 않는다 — 채점용 구성은 템플릿(DEC-20261103-02)."""
    if not (settings.enabled and settings.role_models.get("composer")):
        return None
    return LLMComposer.from_client(OpenAIChatClient(settings, role="composer"))


def run_question(
    query_id: str,
    question: str,
    frames: Frames,
    planner: Planner,
    fallback: Planner | None,
    **options: Any,
) -> PipelineRun:
    """흐름 실행 + 실패를 `AnswerError`로 바꾼다. `options`는 `pipeline.run`의 키워드 인자(runner·check·scope_gap·clock·now)."""
    try:
        return run(query_id, question, planner, frames, fallback=fallback, **options)
    except PipelineError as error:
        code = ERROR_CODES.get(error.code, error.code)
        exit_code = EXIT_CODES.get(error.code, OTHER_ERROR[1])
        reason = describe(error.code, error.trace, error.kind, error.rule_errors)
        raise AnswerError(code, reason.text, classify(question), exit_code, error.trace.to_dict(), reason) from error


def pipeline_options(frames: Frames) -> dict[str, Any]:
    """채점 경로가 `run_question`에 넘기는 판정·후속·바로잡기 구성(평가 도구가 같은 구성으로 기준 답을 만들 때도 쓴다)."""
    return {
        "check": HintCheck(),
        "scope_gap": CountCheck(),
        "missing": missing_metrics,
        "rule_follow": rule_follow(frames),
        "repair": PlanRepair.from_frames(frames),
    }


def answer_run(
    query_id: str,
    question: str,
    *,
    frames_loader: Callable[[], Frames] = load_frames,
    settings_loader: Callable[[], LLMSettings] = llm_settings,
) -> AnswerRun:
    """질문 하나에 06 스키마 답과 추적 로그 재료(파일 입출력 없음). 실패하면 `AnswerError`."""
    timer: TimedPlanner | None = None
    try:
        frames, settings = frames_loader(), settings_loader()
        planner = llm_planner(frames, settings)
        if settings.enabled:
            planner = timer = TimedPlanner(planner)
        fallback = RulesPlanner.from_frames(frames)
        result = run_question(
            query_id, question, frames, planner, fallback, **pipeline_options(frames), composer=composer_for(settings)
        )
        return AnswerRun(result.answer, result.trace.to_dict(), timer.latency_ms if timer else None)
    except AnswerError as error:
        error.llm_latency_ms = timer.latency_ms if timer else None
        raise
    except Exception as exc:  # 예상하지 못한 실패도 stderr JSON 계약으로 낸다
        error = AnswerError(OTHER_ERROR[0], str(exc), classify(question), OTHER_ERROR[1], block_reason=INTERNAL_ERROR)
        error.llm_latency_ms = timer.latency_ms if timer else None
        raise error from exc


def answer(
    query_id: str,
    question: str,
    *,
    frames_loader: Callable[[], Frames] = load_frames,
    settings_loader: Callable[[], LLMSettings] = llm_settings,
) -> dict[str, Any]:
    """질문 하나에 06 스키마 답(파일 입출력 없음). 실패하면 `AnswerError`."""
    return answer_run(query_id, question, frames_loader=frames_loader, settings_loader=settings_loader).answer
