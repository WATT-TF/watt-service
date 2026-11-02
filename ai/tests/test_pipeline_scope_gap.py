"""최종 계획이 "N기" 설비를 덮지 못하면 차단. 합성 설비·합성 질문만 쓴다."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from watt_ai.core import service
from watt_ai.core.count_check import CountCheck
from watt_ai.core.pipeline import PipelineError, run
from watt_ai.core.planning import Plan, PlannedCall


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


@pytest.fixture
def frames(tmp_path):
    return fx.synthetic_frames(tmp_path, DAYS, more={"BR-PV03": DAYS})


class Fixed:
    def __init__(self, *calls):
        self.calls = calls

    def plan(self, question, feedback=()):
        return Plan(tuple(self.calls), "llm", "m", "v")


def _ids(frames):
    head = frames.facilities[0].headquarters
    return head, [f.facility_id for f in frames.facilities if f.headquarters == head]


def _generation(ids):
    return PlannedCall("get_generation", {"facility_ids": ids, "start_date": "2025-01", "end_date": "2025-01"})


def _gap(frames, question, plan):
    return run("S", question, plan, frames, scope_gap=CountCheck())


def test_one_of_counted_facilities_is_blocked(frames):
    head, ids = _ids(frames)
    with pytest.raises(PipelineError) as caught:
        _gap(frames, f"{head} {len(ids)}기의 2025년 1월 발전량", Fixed(_generation(ids[:1])))
    assert caught.value.code == "facility_scope_incomplete" and caught.value.rule_errors == tuple(ids[1:])


def test_all_counted_facilities_answer(frames):
    head, ids = _ids(frames)
    result = _gap(frames, f"{head} {len(ids)}기의 2025년 1월 발전량", Fixed(_generation(ids)))
    assert result.answer["status"] in ("answered", "partial")


def test_without_count_is_not_checked(frames):
    head, ids = _ids(frames)
    assert _gap(frames, f"{head}의 2025년 1월 발전량", Fixed(_generation(ids[:1]))).answer


def test_blocked_answer_has_exit_5_and_reason(frames):
    head, ids = _ids(frames)
    with pytest.raises(service.AnswerError) as caught:
        service.run_question(
            "S",
            f"{head} {len(ids)}기의 2025년 1월 발전량",
            frames,
            Fixed(_generation(ids[:1])),
            None,
            scope_gap=CountCheck(),
        )
    error = caught.value
    assert error.exit_code == 5 and error.block_reason.code == "facility_scope_incomplete" and ids[1] in error.message


def test_facility_list_call_does_not_count_as_computed(frames):
    head, ids = _ids(frames)
    plan = Fixed(PlannedCall("list_facilities", {}), _generation(ids[:1]))
    with pytest.raises(PipelineError) as caught:
        _gap(frames, f"{head} {len(ids)}기의 2025년 1월 발전량", plan)
    assert caught.value.code == "facility_scope_incomplete"
