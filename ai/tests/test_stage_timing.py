"""처리 단계 시간: 도구 호출 합(오류 결과 포함), 끝낸 구간만 기록, 재지 않은 단계는 None."""

from __future__ import annotations

import pytest

from watt_ai.core.stage_timing import StageClock


def clock(*ticks):
    values = iter(ticks)
    return lambda: next(values)


def test_nothing_measured_is_all_none():
    assert StageClock(clock()).to_dict() == {"tools": None, "compose": None, "validate": None}


def test_runner_calls_are_summed_and_passed_through():
    seen = []

    def runner(tool, args, frames):
        seen.append((tool, dict(args), frames))
        return "결과"

    stages = StageClock(clock(0.0, 0.25, 1.0, 1.5))
    timed = stages.timed(runner)
    assert timed("get_generation", {"start_date": "2025-01"}, "F") == "결과"
    assert timed("get_smp", {}, "F") == "결과"
    assert seen == [("get_generation", {"start_date": "2025-01"}, "F"), ("get_smp", {}, "F")]
    assert stages.to_dict()["tools"] == 750


def test_runner_exception_still_counts_and_propagates():
    def runner(tool, args, frames):
        raise RuntimeError("합성 실패")

    stages = StageClock(clock(0.0, 0.1))
    with pytest.raises(RuntimeError):
        stages.timed(runner)("get_smp", {}, None)
    assert stages.to_dict()["tools"] == 100


def test_stage_records_only_when_finished():
    stages = StageClock(clock(1.0, 1.25, 2.0))
    with stages.stage("compose"):
        pass
    with pytest.raises(ValueError), stages.stage("validate"):
        raise ValueError("그 단계에서 차단")
    assert stages.to_dict() == {"tools": None, "compose": 250, "validate": None}
