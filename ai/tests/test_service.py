"""채점 경로 조립(`core.service`): LLM 미설정 → 예비 경로, 실패 → 종료 코드 계약. 합성 CSV만 쓴다(LLM·제공 원본 없음)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from watt_ai.core import service
from watt_ai.core.config import LLMSettings
from watt_ai.core.planning import Plan, PlannedCall
from watt_ai.core.planning.llm import LLMPlanner
from watt_contracts import schema_errors


def _fakes():
    path = Path(__file__).with_name("assembly_fakes.py")
    spec = importlib.util.spec_from_file_location("assembly_fakes", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("assembly_fakes", module)
    spec.loader.exec_module(module)
    return module


fx = _fakes()
DAYS = [f"2025-01-{d:02d}" for d in range(1, 32)]
OFF = LLMSettings("", "", "", 0.0, 1.0, {})
ON = LLMSettings("http://llm.invalid", "m", "", 0.0, 1.0, {})


@pytest.fixture
def frames(tmp_path):
    return fx.synthetic_frames(tmp_path, DAYS)


def ask(frames, question, settings=OFF):
    return service.answer("S1", question, frames_loader=lambda: frames, settings_loader=lambda: settings)


def test_without_llm_settings_the_rules_fallback_answers(frames):
    answer = ask(frames, "가나태양광의 2025년 1월 발전량 합계를 보여 주세요")
    assert schema_errors(answer) == [] and answer["status"] == "answered"
    assert answer["validation"]["schema_ok"] and answer["meta"]["model"] == "none"


def test_out_of_scope_item_is_refused_through_refuse_tool(frames):
    answer = ask(frames, "가나태양광 2025년 1월 REC 발급 내역을 알려 주세요")
    assert answer["status"] == "refused" and "OUT_OF_SCOPE" in answer["data_caveats"] and answer["figures"] == []


def test_question_without_period_has_no_calls_exit_8(frames):
    with pytest.raises(service.AnswerError) as caught:
        ask(frames, "가나태양광 발전량을 알려 주세요")
    error = caught.value
    assert (error.code, error.exit_code, error.classification) == ("no_calls", 8, "ambiguous")
    assert error.trace["fallback_reason"] == "connection"


def test_tool_error_is_exhausted_exit_6(frames):
    bad = PlannedCall("없는_도구", {})

    class Bad:
        def plan(self, question, feedback=()):
            return Plan((bad,), "llm")

    with pytest.raises(service.AnswerError) as caught:
        service.run_question("S2", "합성 질문", frames, Bad(), Bad())
    assert (caught.value.code, caught.value.exit_code) == ("tool_error_exhausted", 6)
    assert caught.value.trace["plans"][0]["calls"][0]["error_code"] == "unknown_tool"


def test_unexpected_exception_is_other_error_exit_7():
    def broken():
        raise OSError("합성 읽기 실패")

    with pytest.raises(service.AnswerError) as caught:
        service.answer("S3", "2025년 1월 발전량", frames_loader=broken, settings_loader=lambda: OFF)
    assert (caught.value.code, caught.value.exit_code, caught.value.classification) == ("other_error", 7, "in_scope")


def test_configured_llm_builds_llm_planner_with_current_prompt(frames):
    planner = service.llm_planner(frames, ON)
    assert isinstance(planner, LLMPlanner) and planner.prompt_version == "plan_v2"
    assert isinstance(service.llm_planner(frames, OFF), service.UnconfiguredPlanner)


def test_facility_rows_skip_facilities_without_data(tmp_path):
    frames = fx.synthetic_frames(tmp_path, DAYS, more={"BR-PV09": []})
    assert [r.facility_id for r in service.facility_rows(frames)] == ["BR-PV01"]


@pytest.mark.parametrize(
    ("question", "status", "expected"),
    [
        ("2025년 1월 발전량", None, "in_scope"),
        ("2030년 1월 발전량", None, "out_of_scope"),
        ("최근 발전량", None, "ambiguous"),
        ("최근 발전량", "refused", "out_of_scope"),
    ],
)
def test_classification_label(question, status, expected):
    assert service.classify(question, status) == expected


def test_answer_run_returns_log_materials_without_llm(frames):
    run = service.answer_run(
        "S1",
        "가나태양광의 2025년 1월 발전량 합계를 보여 주세요",
        frames_loader=lambda: frames,
        settings_loader=lambda: OFF,
    )
    assert run.answer["status"] == "answered"
    assert (run.trace["plan_source"], run.trace["model"], run.trace["fallback_reason"]) == (
        "rules",
        "none",
        "connection",
    )
    assert run.llm_latency_ms is None  # LLM을 부르지 않았다


def test_answer_run_counts_a_failed_llm_call_as_llm_time(frames):
    run = service.answer_run(
        "S1",
        "가나태양광의 2025년 1월 발전량 합계를 보여 주세요",
        frames_loader=lambda: frames,
        settings_loader=lambda: ON,
    )
    assert run.trace["plan_source"] == "rules" and run.trace["fallback_reason"] == "connection"
    assert run.llm_latency_ms is not None and run.llm_latency_ms >= 0


def test_answer_error_carries_llm_time_none_when_llm_is_off(frames):
    with pytest.raises(service.AnswerError) as caught:
        service.answer_run(
            "S1", "가나태양광 발전량을 알려 주세요", frames_loader=lambda: frames, settings_loader=lambda: OFF
        )
    assert caught.value.code == "no_calls" and caught.value.llm_latency_ms is None


def test_blocked_answer_carries_readable_reason(frames):
    with pytest.raises(service.AnswerError) as caught:
        service.answer_run(
            "S1", "가나태양광 발전량을 알려 주세요", frames_loader=lambda: frames, settings_loader=lambda: OFF
        )
    error = caught.value
    assert error.block_reason.code == "no_plan" and error.message == error.block_reason.text
    assert error.message.startswith("계획 모델에 연결하지 못했고")


def test_unexpected_failure_reason_hides_exception_text():
    def broken():
        raise RuntimeError("/비밀/경로")

    with pytest.raises(service.AnswerError) as caught:
        service.answer_run("S1", "합성 질문", frames_loader=broken, settings_loader=lambda: OFF)
    assert "/비밀" not in caught.value.block_reason.text and "/비밀" in caught.value.message
