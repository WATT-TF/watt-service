"""흐름 + LLM 인자 검증: 지적은 재계획 기회가 남은 LLM 계획에만 적용하고, 지적만으로 차단하지 않는다(합성 데이터, LLM 없음)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from watt_ai.core.pipeline import run
from watt_ai.core.planning import Plan, PlannedCall
from watt_ai.core.planning.arg_check import HintCheck
from watt_data.query import registry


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
QUESTION = "가나태양광 2025년 2월 발전량 합계는?"  # 합성 마스터의 설비명(가나태양광) + 합성 기간


class Scripted:
    def __init__(self, source, *plans):
        self.source, self.plans, self.feedbacks = source, list(plans), []

    def plan(self, question, feedback=()):
        self.feedbacks.append(tuple(feedback))
        return Plan(tuple(self.plans[len(self.feedbacks) - 1]), self.source, "fake-model", "plan_vX")


class CountingRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, name, args, frames):
        self.calls.append((name, dict(args)))
        return registry.call(name, args, frames)


def gen(month: str) -> PlannedCall:
    return PlannedCall("get_generation", {"start_date": month, "end_date": month, "facility_ids": ["BR-PV01"]})


@pytest.fixture
def frames(tmp_path):
    return fx.synthetic_frames(tmp_path, DAYS)


def test_flagged_llm_call_is_not_executed_and_triggers_replan(frames):
    planner, runner = Scripted("llm", [gen("2025-01")], [gen("2025-02")]), CountingRunner()
    result = run("Q1", QUESTION, planner, frames, runner=runner, check=HintCheck())
    assert result.replans == 1
    feedback = planner.feedbacks[1][0]
    assert (
        feedback.index == 0 and feedback.error["error"] == "bad_arguments" and feedback.error["field"] == "start_date"
    )
    assert runner.calls == [("get_generation", dict(gen("2025-02").args))]
    assert not result.attempts[0].executed[0].ok
    assert result.answer["status"] == "answered"


def test_last_plan_is_not_checked_so_hints_never_block(frames):
    planner = Scripted("llm", [gen("2025-01")], [gen("2025-01")])
    result = run("Q2", QUESTION, planner, frames, check=HintCheck())
    assert result.replans == 1
    assert result.attempts[-1].executed[0].ok
    assert result.answer["status"] == "answered"


def test_rules_plan_is_not_checked(frames):
    planner = Scripted("rules", [gen("2025-01")])
    result = run("Q3", QUESTION, planner, frames, check=HintCheck())
    assert result.replans == 0 and planner.feedbacks == [()]


def test_matching_llm_plan_runs_once(frames):
    planner = Scripted("llm", [gen("2025-02")])
    result = run("Q4", QUESTION, planner, frames, check=HintCheck())
    assert result.replans == 0
    assert result.answer["meta"]["prompt_version"] == "plan_vX"
