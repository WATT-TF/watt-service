"""계획 시간 감싸개: 호출 합, 실패한 호출도 포함, 안 불렀으면 None."""

from __future__ import annotations

import pytest

from watt_ai.core.planning import Plan
from watt_ai.core.planning.llm import PlanUnavailable
from watt_ai.core.planning.timed import TimedPlanner


class Inner:
    def __init__(self):
        self.seen = []

    def plan(self, question, feedback=()):
        self.seen.append((question, feedback))
        if feedback:
            raise PlanUnavailable("timeout", "합성 시간 초과")
        return Plan((), "llm")


def clock(*ticks):
    values = iter(ticks)
    return lambda: next(values)


def test_not_called_is_none():
    assert TimedPlanner(Inner()).latency_ms is None


def test_sums_calls_including_failures_and_passes_arguments():
    inner = Inner()
    timed = TimedPlanner(inner, clock(0.0, 1.5, 2.0, 2.25))
    assert timed.plan("합성").source == "llm"
    with pytest.raises(PlanUnavailable):
        timed.plan("합성", ("지적",))
    assert timed.latency_ms == 1750
    assert inner.seen == [("합성", ()), ("합성", ("지적",))]
