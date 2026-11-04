"""처리 단계 시간(검증로그 L3 "처리 단계" 칸 재료). 흐름(`pipeline`)이 재고 `Trace.timing`에 담는다. 기록만 하고 분기에 쓰지 않는다.

- `tools`: 도구 실행(`Runner`) 호출 시간 합. 재계획·후속·예비 경로 실행 포함, 오류를 돌려준 호출도 넣는다.
- `compose`·`validate`: `stage(이름)` 구간 시간. 구간이 예외로 끝나면(그 단계에서 차단) 넣지 않는다 — 도달해 끝낸 단계만 채운다.
- 계획 LLM 시간은 여기서 재지 않는다(`planning.timed`). 네 칸을 더해도 전체 응답시간과 같지 않다(인자 검증·계획 바로잡기 등은 빠진다).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from watt_data.query.common import ToolError, ToolResult
from watt_data.query.frames import Frames

from .execution import Runner

STAGES = ("tools", "compose", "validate")


class StageClock:
    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._elapsed: dict[str, float] = {}

    def timed(self, runner: Runner) -> Runner:
        """`runner`를 감싸 호출 시간을 `tools`에 더한다. 인자·결과는 그대로 넘긴다."""

        def call(tool: str, args: Mapping[str, Any], frames: Frames) -> ToolResult | ToolError:
            started = self._clock()
            try:
                return runner(tool, args, frames)
            finally:
                self._add("tools", self._clock() - started)

        return call

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        started = self._clock()
        yield
        self._add(name, self._clock() - started)

    def to_dict(self) -> dict[str, int | None]:
        """단계별 밀리초. 재지 않은 단계는 None(0으로 채우지 않는다)."""
        return {name: None if name not in self._elapsed else max(0, int(self._elapsed[name] * 1000)) for name in STAGES}

    def _add(self, name: str, seconds: float) -> None:
        self._elapsed[name] = self._elapsed.get(name, 0.0) + seconds
