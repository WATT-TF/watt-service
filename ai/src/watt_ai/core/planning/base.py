"""계획 타입과 `Planner` 경계.

계획기는 질문을 받아 도구 이름·인자 목록만 낸다. 숫자를 계산하지 않고, 실행·판정·조립은 뒤 단계가 한다.
재계획 때는 앞 시도의 도구 오류·인자 검증 지적(`ToolFeedback`)을 받는다(재계획 1회, DEC-20261031-01 결정 4).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Literal, Protocol, runtime_checkable

from watt_data.query.judgement import Purpose

PlanSource = Literal["llm", "rules"]


@dataclass(frozen=True)
class PlannedCall:
    """도구 호출 하나. `args`는 계획기가 낸 원래 인자(기본값 채우기 전) — 판정기가 요청 기간을 여기서 읽는다."""

    tool: str
    args: Mapping[str, Any]
    purpose: Purpose | None = None  # 월별 조회의 요청 목적. None = series

    def __post_init__(self) -> None:
        object.__setattr__(self, "args", MappingProxyType(dict(self.args)))


@dataclass(frozen=True)
class Plan:
    calls: tuple[PlannedCall, ...]
    source: PlanSource
    model: str = "none"
    prompt_version: str = "none"


@dataclass(frozen=True)
class ToolFeedback:
    """재계획에 넘기는 앞 시도의 도구 오류(인자 검증 지적 포함). `index`는 그 계획 안의 호출 위치."""

    index: int
    tool: str
    error: Mapping[str, Any] = field(default_factory=dict)  # ToolError.to_dict()


class Planner(Protocol):
    def plan(self, question: str, feedback: Sequence[ToolFeedback] = ()) -> Plan: ...


@dataclass(frozen=True)
class RankRow:
    """순위 결과 한 행. `value`는 반올림하지 않은 값 그대로다(DEC-20261031-01 결정 2)."""

    date: str
    value: float


@dataclass(frozen=True)
class RankedCall:
    """후속 계획에 넘기는 1단계 순위 호출과 결과."""

    args: Mapping[str, Any]
    rows: tuple[RankRow, ...]


@runtime_checkable
class FollowUpPlanner(Protocol):
    """결과 기반 후속 계획을 낼 수 있는 계획기. 계획이 비면 호출을 내지 못한 것이다(흐름이 partial로 낮춘다)."""

    def follow_up(self, question: str, ranked: Sequence[RankedCall], feedback: Sequence[ToolFeedback] = ()) -> Plan: ...
