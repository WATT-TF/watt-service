"""흐름(`core.pipeline`) — 계획 → 실행 → 재계획 1회 → 판정 → 조립 → 검증. 합성 CSV와 고정 계획기만 쓴다(LLM 없음)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from watt_ai.core.pipeline import MAX_PLANS, PipelineError, run
from watt_ai.core.planning import Plan, PlannedCall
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
DAYS = [f"2025-01-{d:02d}" for d in range(1, 32)] + [f"2025-02-{d:02d}" for d in range(1, 29)]


class Scripted:
    """시도마다 정해 둔 계획을 낸다. 받은 피드백을 기록한다."""

    def __init__(self, *plans: list[PlannedCall]) -> None:
        self.plans, self.feedbacks = list(plans), []

    def plan(self, question, feedback=()):
        self.feedbacks.append(tuple(feedback))
        return Plan(tuple(self.plans[len(self.feedbacks) - 1]), "rules")


def gen(start: str, end: str, **extra) -> PlannedCall:
    return PlannedCall("get_generation", {"start_date": start, "end_date": end, "facility_ids": ["BR-PV01"], **extra})


@pytest.fixture
def frames(tmp_path):
    return fx.synthetic_frames(tmp_path, DAYS)


def test_two_periods_answer_passes_schema_with_derived_figures(frames):
    run_ = run("Q1", "합성 질문", Scripted([gen("2025-01", "2025-01"), gen("2025-02", "2025-02")]), frames)
    answer = run_.answer
    assert schema_errors(answer) == []
    assert answer["status"] == "answered"
    assert answer["validation"]["schema_ok"] and answer["validation"]["figures_traceable"]
    assert {"kWh", "배"} <= {f["unit"] for f in answer["figures"]}
    assert all(0 <= f["source_ref"] < len(answer["evidence"]) for f in answer["figures"])
    assert answer["meta"]["retry_count"] == 0 and run_.replans == 0


def test_tool_error_triggers_one_replan_with_feedback(frames):
    bad = PlannedCall("get_generation", {"start_date": "2025-01", "end_date": "2025-01", "aggregation": "sum"})
    planner = Scripted([bad], [gen("2025-01", "2025-01")])
    run_ = run("Q2", "합성 질문", planner, frames)
    assert run_.replans == 1
    assert planner.feedbacks[1][0].error["error"] == "bad_arguments"
    assert run_.answer["status"] == "answered"


def test_tool_error_after_last_plan_fails_without_partial_answer(frames):
    bad = PlannedCall("없는_도구", {})
    with pytest.raises(PipelineError) as caught:
        run("Q3", "합성 질문", Scripted(*([[gen("2025-01", "2025-01"), bad]] * MAX_PLANS)), frames)
    assert caught.value.code == "tool_error"


def test_tool_error_replans_only_once(frames):
    bad = PlannedCall("없는_도구", {})
    planner = Scripted([bad], [bad], [gen("2025-01", "2025-01")])
    with pytest.raises(PipelineError):
        run("Q12", "합성 질문", planner, frames)
    assert len(planner.feedbacks) == MAX_PLANS == 2


def test_empty_plan_is_an_error(frames):
    with pytest.raises(PipelineError) as caught:
        run("Q4", "합성 질문", Scripted([]), frames)
    assert caught.value.code == "no_calls"


def test_period_outside_data_is_refused_with_zero_row_evidence(frames):
    answer = run("Q5", "합성 질문", Scripted([gen("2030-01", "2030-01")]), frames).answer
    assert answer["status"] == "refused"
    assert answer["figures"] == []
    assert "OUT_OF_SCOPE" in answer["data_caveats"]
    assert schema_errors(answer) == []


def test_answer_with_unknown_top_level_field_fails_schema(frames):
    """검증기 task: 06 스키마는 additionalProperties=false라 계약 밖 필드(예: missing_facilities)는 스키마 검증에서 막힌다."""
    answer = run("Q7", "합성 질문", Scripted([gen("2025-01", "2025-01")]), frames).answer
    answer["missing_facilities"] = ["BR-PV01"]
    assert schema_errors(answer)


def test_validation_failure_blocks_without_replanning(frames, monkeypatch):
    """검증 실패는 계획 문제가 아니다: 재계획 없이 차단하고 사유를 남긴다."""
    from watt_ai.core import finalize
    from watt_ai.core.summary import SummaryParts

    monkeypatch.setattr(finalize, "summary_parts", lambda *_: SummaryParts("합계는 9,999,999 kWh입니다."))
    planner = Scripted([gen("2025-01", "2025-01")])
    with pytest.raises(PipelineError) as caught:
        run("Q9", "합성 질문", planner, frames)
    assert caught.value.code == "not_traceable"
    assert "9,999,999" in str(caught.value)
    assert len(planner.feedbacks) == 1


def test_caveat_mismatch_with_judgement_blocks(frames, monkeypatch):
    from watt_ai.core import finalize

    real = finalize.assemble

    def drop_caveats(executed, judgement, frames_):
        got = real(executed, judgement, frames_)
        return got.__class__(got.status, got.figures, got.evidence, ("NO_WEATHER_2026",))

    monkeypatch.setattr(finalize, "assemble", drop_caveats)
    with pytest.raises(PipelineError) as caught:
        run("Q10", "합성 질문", Scripted([gen("2025-01", "2025-01")]), frames)
    assert caught.value.code == "caveats_invalid"


def test_context_reads_master_ids_and_data_period_boundaries(frames):
    from watt_ai.core.validation_context import build_context

    call = gen("2025-01", "2025-01")
    answer = run("Q11", "합성 질문", Scripted([call]), frames).answer
    context = build_context(answer, (call,), frames)
    assert "BR-PV01" in context.known_facilities and context.request_facilities == {"BR-PV01"}
    assert {"2023-11-01", "2026-08-31"} <= context.boundary_dates
    assert {"2025-01-01", "2025-01-31"} <= context.request_dates


def ticking():
    """부를 때마다 0.01초씩 가는 가짜 시계(단계 시간이 0보다 크게 남는지 본다)."""
    now = [0.0]

    def tick():
        now[0] += 0.01
        return now[0]

    return tick


def test_stage_timing_is_recorded_in_trace_not_in_answer(frames):
    run_ = run("Q13", "합성 질문", Scripted([gen("2025-01", "2025-01")]), frames, clock=ticking())
    timing = run_.trace.timing
    assert set(timing) == {"tools", "compose", "validate"} and all(v and v > 0 for v in timing.values())
    assert run_.trace.to_dict()["timing_ms"] == timing
    assert schema_errors(run_.answer) == [] and set(run_.answer["meta"]) == {
        "model",
        "prompt_version",
        "generated_at",
        "latency_ms",
        "retry_count",
    }


def test_blocked_run_keeps_timing_up_to_the_stage_reached(frames, monkeypatch):
    bad = PlannedCall("없는_도구", {})
    with pytest.raises(PipelineError) as caught:
        run("Q14", "합성 질문", Scripted(*([[bad]] * MAX_PLANS)), frames, clock=ticking())
    assert caught.value.code == "tool_error"
    timing = caught.value.trace.timing
    assert timing["tools"] > 0 and timing["compose"] is None and timing["validate"] is None

    from watt_ai.core import finalize
    from watt_ai.core.summary import SummaryParts

    monkeypatch.setattr(finalize, "summary_parts", lambda *_: SummaryParts("합계는 9,999,999 kWh입니다."))
    with pytest.raises(PipelineError) as caught:
        run("Q15", "합성 질문", Scripted([gen("2025-01", "2025-01")]), frames, clock=ticking())
    assert caught.value.code == "not_traceable"
    timing = caught.value.trace.timing
    assert timing["tools"] > 0 and timing["compose"] > 0 and timing["validate"] is None
