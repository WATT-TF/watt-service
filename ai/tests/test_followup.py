"""결과 기반 후속 단계(`core.followup`) — 합성 CSV와 고정 계획기(LLM 없음). DEC-20261031-01 결정 2~4."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from watt_ai.core.pipeline import run
from watt_ai.core.planning import Plan, PlannedCall, RankedCall, RankRow
from watt_ai.core.planning.llm import follow_up_message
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
SPAN = {"start_date": "2025-01-01", "end_date": "2025-01-31"}
RANK = PlannedCall("get_daily_ranking", {"metric": "발전량", "order": "top", "n": 1, **SPAN})


class Scripted:
    """첫 계획과 후속 계획을 정해 둔 대로 낸다. `follow`의 항목이 함수면 순위 결과를 받아 호출을 만든다."""

    def __init__(self, first, *follow):
        self.first, self.follow, self.ranked, self.feedbacks = first, list(follow), [], []

    def plan(self, question, feedback=()):
        return Plan(tuple(self.first), "llm", "fake", "plan_test")

    def follow_up(self, question, ranked, feedback=()):
        self.ranked.append(ranked)
        self.feedbacks.append(tuple(feedback))
        step = self.follow.pop(0)
        calls = step(ranked) if callable(step) else step
        return Plan(tuple(calls), "llm", "fake", "plan_test")


def same_day(ranked):
    day = ranked[0].rows[0].date
    return [PlannedCall("get_capacity_factor", {"start_date": day, "end_date": day})]


def always_missing(question, plan):
    """이용률 호출이 계획에 들어오기 전까지 빠졌다고 본다."""
    return () if any(c.tool == "get_capacity_factor" for c in plan.calls) else ("이용률",)


@pytest.fixture
def frames(tmp_path):
    return fx.synthetic_frames(tmp_path, DAYS)


def test_date_follow_up_merges_both_steps_into_one_answer(frames):
    planner = Scripted([RANK], same_day)
    result = run("Q1", "합성 질문", planner, frames, missing=always_missing)
    assert schema_errors(result.answer) == []
    assert result.answer["status"] == "answered"
    assert "%" in {f["unit"] for f in result.answer["figures"]}
    assert result.trace.follow_ups == 1 and result.replans == 0
    assert len(result.judgement.calls) == 2


def test_no_missing_metric_skips_follow_up(frames):
    planner = Scripted([RANK])
    result = run("Q2", "합성 질문", planner, frames, missing=lambda q, p: ())
    assert planner.ranked == [] and result.trace.follow_ups == 0


def test_empty_follow_up_lowers_answer_to_partial(frames):
    result = run("Q3", "합성 질문", Scripted([RANK], []), frames, missing=always_missing)
    assert result.answer["status"] == "partial" and result.trace.follow_up_failed == "empty_plan"
    assert "계산하지 못했습니다" in result.answer["answer_summary"]


def test_unlinked_call_gets_one_replan_then_partial_from_first_step(frames):
    wrong = [PlannedCall("get_capacity_factor", SPAN)]
    planner = Scripted([RANK], wrong, wrong)
    result = run("Q4", "합성 질문", planner, frames, missing=always_missing)
    assert result.answer["status"] == "partial"
    assert result.trace.follow_up_failed == "exhausted"
    assert "not_linked" in planner.feedbacks[1][0].error["message"]
    assert "%" not in {f["unit"] for f in result.answer["figures"]}  # 잇지 못한 호출의 값을 내지 않는다


def test_replan_fixes_the_link(frames):
    planner = Scripted([RANK], [PlannedCall("get_capacity_factor", SPAN)], same_day)
    result = run("Q5", "합성 질문", planner, frames, missing=always_missing)
    assert result.answer["status"] == "answered" and result.trace.follow_up_failed is None


def test_follow_up_message_carries_rank_value_unrounded():
    ranked = [RankedCall({"metric": "일사량", "order": "top"}, (RankRow("2099-01-02", 12.345678912345),))]
    text = follow_up_message(ranked, ())
    assert "12.345678912345" in text and "2099-01-02" in text and "get_conditional_summary" in text


def test_planner_without_follow_up_keeps_first_step_answer(frames):
    class Plain:
        def plan(self, question, feedback=()):
            return Plan((RANK,), "llm", "fake", "plan_test")

    result = run("Q7", "합성 질문", Plain(), frames, missing=always_missing)
    assert result.answer["status"] == "answered" and result.trace.follow_ups == 0


def test_success_with_metric_still_missing_keeps_values_but_is_partial(frames):
    result = run("Q8", "합성 질문", Scripted([RANK], same_day), frames, missing=lambda q, p: ("SMP",))
    assert result.answer["status"] == "partial" and result.trace.follow_up_failed == "metric_still_missing"
    assert "%" in {f["unit"] for f in result.answer["figures"]}


def test_follow_up_on_other_facility_is_rejected(tmp_path):
    frames = fx.synthetic_frames(tmp_path, DAYS, more={"BR-PV03": DAYS})
    rank = PlannedCall("get_daily_ranking", {"metric": "발전량", "n": 1, "facility_ids": ["BR-PV01"], **SPAN})

    def other(ranked):
        day = ranked[0].rows[0].date
        return [PlannedCall("get_capacity_factor", {"start_date": day, "end_date": day, "facility_ids": ["BR-PV03"]})]

    planner = Scripted([rank], other, other)
    result = run("Q9", "합성 질문", planner, frames, missing=always_missing)
    assert result.answer["status"] == "partial" and result.trace.follow_up_failed == "exhausted"
    assert "설비 범위" in planner.feedbacks[1][0].error["message"]


def test_rule_follow_runs_when_llm_follow_up_is_empty(frames):
    def rules(question, ranked, labels):
        return tuple(same_day(ranked))

    result = run("Q10", "합성 질문", Scripted([RANK], []), frames, missing=always_missing, rule_follow=rules)
    assert result.answer["status"] == "answered" and result.trace.follow_up_failed is None
    assert "%" in {f["unit"] for f in result.answer["figures"]}


def test_rule_follow_that_fails_the_link_stays_partial(frames):
    def rules(question, ranked, labels):
        return (PlannedCall("get_capacity_factor", SPAN),)

    result = run("Q11", "합성 질문", Scripted([RANK], []), frames, missing=always_missing, rule_follow=rules)
    assert result.answer["status"] == "partial" and result.trace.follow_up_failed == "empty_plan"
    assert "%" not in {f["unit"] for f in result.answer["figures"]}
