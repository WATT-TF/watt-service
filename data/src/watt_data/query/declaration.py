"""도구 선언(호출 쪽) 타입과 공통 인자 조각.

선언은 OpenAI 호환 `tools` 형식이다. ai 도구 정의와 gemma v4.1 학습이 `registry.declarations()`의 같은 선언을 쓴다.
`registry`는 이 JSON Schema로 인자를 검사하므로, 선언과 실제 검사가 따로 놀지 않는다.
이름·인자·enum·설명을 바꾸면 gemma 재학습이 필요하다(확정 스키마 0절).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from . import metrics as m
from .common import Coverage, Members, ToolError, ToolResult
from .selection import FacilitySelection, Period

if TYPE_CHECKING:
    from .frames import Frames


@dataclass(frozen=True)
class ToolSpec:
    """도구 하나의 이름·설명·인자 스키마.

    `all_or_none`: 함께 주거나 함께 생략해야 하는 인자 묶음. 선언 JSON에는 넣지 않고 `registry`가 검사한다.
    """

    name: str
    description: str
    properties: Mapping[str, Mapping[str, Any]]
    required: tuple[str, ...] = ()
    all_or_none: tuple[tuple[str, ...], ...] = ()

    def __post_init__(self) -> None:
        unknown = [
            k for k in (*self.required, *(k for group in self.all_or_none for k in group)) if k not in self.properties
        ]
        if unknown:
            raise ValueError(f"{self.name}: 선언에 없는 인자 {unknown}")

    @property
    def parameters(self) -> dict[str, Any]:
        """인자 JSON Schema. 선언에 없는 인자는 받지 않는다(의미가 바뀌는 인자를 조용히 버리지 않기 위해)."""
        return {
            "type": "object",
            "properties": {name: dict(schema) for name, schema in self.properties.items()},
            "required": list(self.required),
            "additionalProperties": False,
        }

    def declaration(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.parameters},
        }


@dataclass(frozen=True)
class ToolCall:
    """검사를 통과한 호출. 공통 처리(기간·설비·members)는 `registry`가 미리 해 둔다.

    - `args`: 선언 스키마로 검사하고 기본값을 채운 인자(읽기 전용).
    - `period`: 요청 기간, `window`: 지원 범위로 자른 기간(겹치지 않으면 None), `clipped`: 잘렸는지.
    - `selection`·`members`·`member_coverage`: `facility_ids`를 받는 도구만 채운다.
    - `named`: 그중 직접 지명한 설비 ID(본부·설치유형·생략으로 들어온 설비 제외). 근거 filter에 남길 설비를 정한다.
    """

    tool: str
    args: Mapping[str, Any]
    period: Period | None = None
    window: Period | None = None
    clipped: bool = False
    selection: FacilitySelection | None = None
    members: Members | None = None
    member_coverage: tuple[Coverage, ...] = ()
    named: tuple[str, ...] = ()


Runner = Callable[[ToolCall, "Frames"], "ToolResult | ToolError"]


@dataclass(frozen=True)
class Tool:
    """선언 + 실행 함수. `run`이 None이면 아직 구현 전(호출하면 `not_implemented` 오류)."""

    spec: ToolSpec
    run: Runner | None = None


def frozen(mapping: Mapping[str, Any]) -> Mapping[str, Any]:
    return MappingProxyType(dict(mapping))


def enum(values: list[str] | tuple[str, ...], description: str = "", default: str | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "string", "enum": list(values)}
    if description:
        schema["description"] = description
    if default is not None:
        schema["default"] = default
    return schema


DATE = {
    "type": "string",
    "pattern": r"^\d{4}-\d{2}(-\d{2})?$",
    "description": "YYYY-MM-DD 또는 YYYY-MM(그달 1일·말일). 양끝 포함",
}
FACILITY_IDS = {
    "type": "array",
    "items": {"type": "string"},
    "description": (
        "설비ID(예: BR-PV03)·설비명·발전본부명("
        + "·".join(m.HEADQUARTERS)
        + ")·설치유형("
        + "·".join(m.INSTALL_TYPES)
        + ")을 여러 개 넣을 수 있다. 생략하면 전체 설비"
    ),
}
AGGREGATION = enum(m.AGGREGATIONS, "sum 합계·mean 평균·max 최댓값·min 최솟값")
OPERATOR = enum(m.OPERATORS, "조건 비교 연산자")
THRESHOLD = {"type": "number", "description": "조건 기준값(조건 항목의 단위)"}
CONDITION_METRIC = enum(m.names(m.CONDITION_METRICS), "날짜를 고르는 조건 항목(기상·SMP)")
PERIOD = {"start_date": DATE, "end_date": DATE}
PERIOD_REQUIRED = ("start_date", "end_date")
