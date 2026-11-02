"""도구 등록부: 도구 이름 → 선언·실행 함수, 선언 JSON 한 벌, 공통 처리를 거친 호출.

새 도구 = `tools/<도구>.py` 1개 + 아래 `TOOLS`에 1줄. 이름으로 분기(`if name == …`)하지 않는다.
`call`은 선언과 같은 JSON Schema로 인자를 검사하고, 기간 해석·설비 펼침·members를 한 번에 해서 도구에 넘긴다.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from jsonschema import Draft202012Validator

from .common import ToolError, ToolResult
from .declaration import Tool, ToolCall
from .frames import Frames
from .selection import FacilitySelection, clip, expand_facilities, named_facilities, parse_period, split_members
from .tools import capacity, conditional, facilities, generation, monthly, ranking, refuse, settlement, smp, weather

TOOLS: tuple[Tool, ...] = (
    facilities.TOOL,
    generation.TOOL,
    capacity.TOOL,
    settlement.TOOL,
    weather.TOOL,
    smp.TOOL,
    ranking.TOOL,
    monthly.TOOL,
    conditional.TOOL,
    refuse.TOOL,
)
_BY_NAME = {tool.spec.name: tool for tool in TOOLS}
if len(_BY_NAME) != len(TOOLS):
    raise RuntimeError("도구 이름이 겹친다")
_VALIDATORS = {name: Draft202012Validator(tool.spec.parameters) for name, tool in _BY_NAME.items()}


def tool_names() -> list[str]:
    return list(_BY_NAME)


def declarations() -> list[dict[str, Any]]:
    """OpenAI 호환 `tools` 선언(등록 순서). ai 도구 정의와 gemma v4.1 학습이 이 목록을 쓴다."""
    return [tool.spec.declaration() for tool in TOOLS]


def call(name: str, args: Any, frames: Frames) -> ToolResult | ToolError:
    """도구 호출. 잘못된 이름·인자는 예외 대신 `ToolError`로 돌려준다(LLM 재계획용)."""
    tool = _BY_NAME.get(name)
    if tool is None:
        return ToolError("unknown_tool", f"없는 도구: {name}", "name", tuple(_BY_NAME))
    prepared = prepare(tool, args, frames)
    if isinstance(prepared, ToolError):
        return prepared
    if tool.run is None:
        return ToolError("not_implemented", f"{name}은 아직 구현되지 않았다")
    return tool.run(prepared, frames)


def prepare(tool: Tool, args: Any, frames: Frames) -> ToolCall | ToolError:
    """인자 검사·기본값 채우기·기간·설비·members 공통 처리. 도구별 계산은 하지 않는다."""
    spec = tool.spec
    if not isinstance(args, Mapping):
        return ToolError("bad_arguments", "인자는 JSON 객체여야 한다")
    error = _schema_error(spec.name, args)
    if error:
        return error
    filled = {**{k: s["default"] for k, s in spec.properties.items() if "default" in s}, **args}
    for group in spec.all_or_none:
        given = [k for k in group if k in args]
        if given and len(given) != len(group):
            return ToolError("bad_arguments", f"{'·'.join(group)}는 함께 주거나 함께 생략한다", given[0])
    call = ToolCall(spec.name, MappingProxyType(filled))
    if "start_date" not in spec.properties:
        return call
    period = parse_period(filled["start_date"], filled["end_date"])
    if isinstance(period, ToolError):
        return period
    window, clipped = clip(period)
    call = ToolCall(spec.name, call.args, period, window, clipped)
    if "facility_ids" not in spec.properties:
        return call
    selection = expand_facilities(filled.get("facility_ids"), frames.facilities)
    if isinstance(selection, ToolError):
        return selection
    return _with_members(call, selection, frames)


def _with_members(call: ToolCall, selection: FacilitySelection, frames: Frames) -> ToolCall:
    members, parts = split_members(selection.facility_ids, frames.facility_periods, call.window)
    named = named_facilities(call.args.get("facility_ids"), frames.facilities)  # 펼치기에 성공했으면 오류가 아니다
    return ToolCall(
        call.tool,
        call.args,
        call.period,
        call.window,
        call.clipped,
        selection,
        members,
        member_coverage=parts,
        named=() if isinstance(named, ToolError) else named,
    )


def _schema_error(name: str, args: Mapping[str, Any]) -> ToolError | None:
    errors = sorted(_VALIDATORS[name].iter_errors(dict(args)), key=lambda e: list(e.absolute_path))
    if not errors:
        return None
    names = _name_error(name, args)
    if names:
        return names
    first = errors[0]
    field = str(first.absolute_path[0]) if first.absolute_path else None
    valid: tuple[str, ...] = ()
    if first.validator == "enum":
        valid = tuple(str(v) for v in first.validator_value)
    return ToolError("bad_arguments", f"{field or '인자'}: {first.message}", field, valid)


def _name_error(name: str, args: Mapping[str, Any]) -> ToolError | None:
    """인자 이름 오류: 선언에 없는 인자와 빠진 필수 인자를 한 문장으로 알린다(재계획에서 이름을 고칠 수 있게).

    다른 도구의 인자 이름을 쓰면 두 오류가 함께 나는데, 한쪽만 알리면 같은 호출이 되풀이된다. `valid` = 선언된 인자 이름.
    """
    spec = _BY_NAME[name].spec
    extra = sorted(set(args) - set(spec.properties))
    missing = [k for k in spec.required if k not in args]
    if not extra and not missing:
        return None
    parts = [f"{name}에 없는 인자: {', '.join(extra)}"] if extra else []
    parts += [f"빠진 필수 인자: {', '.join(missing)}"] if missing else []
    return ToolError("bad_arguments", "; ".join(parts), (extra or missing)[0], tuple(spec.properties))
