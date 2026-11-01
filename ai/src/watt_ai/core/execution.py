"""도구 실행: 계획의 호출을 `watt_data.query.registry`로 실행하고 판정기 입력(`CallRecord`)으로 바꾼다.

계산은 하지 않는다. 잘못된 이름·인자는 registry가 `ToolError`로 돌려주고, 그 오류를 재계획 재료로 모은다.
실행 함수는 주입할 수 있다(테스트에서 가짜 도구로 교체).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from watt_data.query import registry
from watt_data.query.common import ToolError, ToolResult
from watt_data.query.frames import Frames
from watt_data.query.judgement import CallRecord

from .planning import Plan, PlannedCall, ToolFeedback

Runner = Callable[[str, Mapping[str, Any], Frames], "ToolResult | ToolError"]


@dataclass(frozen=True)
class ExecutedCall:
    call: PlannedCall
    result: ToolResult | ToolError

    @property
    def ok(self) -> bool:
        return isinstance(self.result, ToolResult)

    def record(self) -> CallRecord:
        return CallRecord(self.call.tool, self.call.args, self.result, purpose=self.call.purpose)


def execute(
    plan: Plan,
    frames: Frames,
    runner: Runner = registry.call,
    rejected: Mapping[int, ToolError] | None = None,
) -> tuple[ExecutedCall, ...]:
    """호출 순서를 그대로 지킨다(조립의 evidence·source_ref 순서가 계획 순서를 따른다).

    `rejected`(호출 위치 → 인자 검증 지적)에 든 호출은 실행하지 않고 그 지적을 결과로 둔다 — 재계획 재료가 된다.
    """
    rejected = rejected or {}
    return tuple(
        ExecutedCall(call, rejected[i] if i in rejected else runner(call.tool, dict(call.args), frames))
        for i, call in enumerate(plan.calls)
    )


def feedback(executed: Sequence[ExecutedCall]) -> tuple[ToolFeedback, ...]:
    return tuple(
        ToolFeedback(index, item.call.tool, item.result.to_dict())
        for index, item in enumerate(executed)
        if isinstance(item.result, ToolError)
    )
