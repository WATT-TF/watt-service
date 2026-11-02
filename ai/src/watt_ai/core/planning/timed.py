"""계획 LLM 호출 시간을 재는 `Planner` 감싸개. 실패한 호출(시간 초과 등)에 걸린 시간도 합에 넣는다."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence

from .base import FollowUpPlanner, Plan, Planner, RankedCall, ToolFeedback


class TimedPlanner:
    def __init__(self, inner: Planner, clock: Callable[[], float] = time.perf_counter) -> None:
        self._inner, self._clock = inner, clock
        self._elapsed: float | None = None

    def plan(self, question: str, feedback: Sequence[ToolFeedback] = ()) -> Plan:
        started = self._clock()
        try:
            return self._inner.plan(question, feedback)
        finally:
            self._elapsed = (self._elapsed or 0.0) + self._clock() - started

    def follow_up(self, question: str, ranked: Sequence[RankedCall], feedback: Sequence[ToolFeedback] = ()) -> Plan:
        """감싼 계획기가 후속 계획을 못 내면 빈 계획이다."""
        if not isinstance(self._inner, FollowUpPlanner):
            return Plan((), "llm")
        started = self._clock()
        try:
            return self._inner.follow_up(question, ranked, feedback)
        finally:
            self._elapsed = (self._elapsed or 0.0) + self._clock() - started

    @property
    def latency_ms(self) -> int | None:
        """호출 시간 합(밀리초). 아직 호출하지 않았으면 None."""
        return None if self._elapsed is None else max(0, int(self._elapsed * 1000))
