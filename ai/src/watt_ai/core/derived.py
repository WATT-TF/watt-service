"""파생 수치(절대차·비율) — DEC-20261030-01(M3, 쟁점 F).

계산과 "파생에 쓸 호출인가"는 data 순수 함수(`watt_data.query.compare`)가 한다. 이 모듈은 어떤 두 호출을 짝지을지와
figure 이름·산식만 정한다.

발동 조건(질의 문구와 무관한 일반 규칙):
- "같은 종류 호출" = 도구가 같고, 기간·설비(`start_date`·`end_date`·`facility_ids`)를 뺀 나머지 인자가 기본값까지
  모두 같은 호출(`value_basis`·`aggregation`·`metric` 포함). 그런 호출이 **정확히 2개**이고 기간 또는 설비가 다를 때만 낸다.
- 두 호출이 `compare.pair_derivable`이어야 한다. 호출마다 기상 호출이 아니고 실제 계산 기간이 요청 기간보다 짧지 않으며
  (결정 8·9), 짝으로는 요청 설비가 같은데 넣은 설비가 다르지 않다(결정 10, 예: 보령 6기 2025-05 vs 2026-05).
- 각 호출의 대표 값(`compare.representative`) 1개끼리만 계산한다. 여러 달 월별 시계열·순위는 대표 값이 없다.
- 절대차는 하나(이름에 큰 쪽 `>`, 같으면 `=`), 비율은 양방향(이름에 분자 ÷ 분모). 값은 `compare.compare`가 낸다.
- 단위가 %인 값의 절대차는 뜻이 %p다. unit은 %(06 enum에 %p 없음), 이름에 `절대차(%p, …)`, 요약은 `display_unit`으로 %p를 쓴다.
- a = 계획 순서상 앞 호출. 파생 figure의 설비·기간은 null이다(두 근거에 걸친 값이라 한 근거 범위에 넣지 않는다).
  `source_ref`는 뒤 호출 대표 값의 근거 줄, 두 호출의 실제 계산 범위(`usage.start~end`, 요청 설비)는 `name`·`formula`에 적는다.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Mapping, Sequence
from functools import cache
from typing import Any

from watt_data.query import registry
from watt_data.query.common import ToolResult
from watt_data.query.compare import Derived, compare, pair_derivable, representative
from watt_data.query.frames import Frames

from .execution import ExecutedCall
from .figures import Figure

SCOPE_ARGS = frozenset({"start_date", "end_date", "facility_ids"})
# 단위가 %인 값끼리 뺀 값은 뜻이 %p다. 06 unit enum에 %p가 없어 unit은 %로 두고 이름·요약에 %p를 적는다(결정 2 보완)
PERCENT, PERCENT_POINT = "%", "%p"
_POINT_MARK = f"절대차({PERCENT_POINT}, "


def derived_figures(executed: Sequence[ExecutedCall], offsets: Sequence[int], frames: Frames) -> list[Figure]:
    groups: dict[str, list[int]] = defaultdict(list)
    for index, item in enumerate(executed):
        if isinstance(item.result, ToolResult):
            groups[_kind(item.call.tool, item.call.args)].append(index)
    figures: list[Figure] = []
    for indexes in groups.values():
        if len(indexes) != 2:
            continue
        first, second = (executed[i] for i in indexes)
        if _scope(first.call.args) == _scope(second.call.args):
            continue
        figures += _pair(first, second, offsets[indexes[1]], frames)
    return figures


def _pair(first: ExecutedCall, second: ExecutedCall, offset_b: int, frames: Frames) -> list[Figure]:
    ra, rb = first.result, second.result
    if not (isinstance(ra, ToolResult) and isinstance(rb, ToolResult) and pair_derivable(ra, rb, frames)):
        return []
    a, b = representative(ra), representative(rb)
    if a is None or b is None:
        return []
    ref = offset_b + b.evidence
    span = {"a": _describe(first), "b": _describe(second)}
    return [_figure(d, a.label, a.formula, span, ref) for d in compare(a, b)]


def _figure(derived: Derived, label: str, formula: str, span: Mapping[str, str], ref: int) -> Figure:
    if derived.kind == "difference":
        big, small = ("a", "b") if derived.larger == "a" else ("b", "a")
        mark = "=" if derived.larger == "same" else ">"
        point = f"{PERCENT_POINT}, " if derived.unit == PERCENT else ""
        name = f"{label} 절대차({point}{span[big]} {mark} {span[small]})"
        how = f"|({span['b']}) − ({span['a']})| of {formula}"
    else:
        top = derived.numerator or "b"
        bottom = "a" if top == "b" else "b"
        name = f"{label} 비율({span[top]} ÷ {span[bottom]})"
        how = f"({span[top]}) ÷ ({span[bottom]}) of {formula}"
    return Figure(name, derived.value, derived.unit, how, None, None, None, ref)


def display_unit(figure: Mapping[str, Any]) -> str:
    """요약에 쓸 단위. %인 값의 절대차 figure는 %p, 나머지는 figure `unit` 그대로."""
    unit = figure["unit"]
    return PERCENT_POINT if unit == PERCENT and _POINT_MARK in str(figure.get("name", "")) else unit


def _describe(item: ExecutedCall) -> str:
    """실제 계산 범위(`usage.start~end`)와 요청 설비. 파생은 잘리지 않은 호출만 하므로 요청 기간과 같은 날짜다."""
    usage = item.result.usage if isinstance(item.result, ToolResult) else None
    facilities = item.call.args.get("facility_ids")
    who = f" {'·'.join(map(str, facilities))}" if facilities else ""
    when = (
        f"{usage.start}~{usage.end}"
        if usage
        else f"{item.call.args.get('start_date')}~{item.call.args.get('end_date')}"
    )
    return f"{when}{who}"


def _scope(args: Mapping[str, Any]) -> str:
    return _canonical({k: v for k, v in args.items() if k in SCOPE_ARGS})


def _kind(tool: str, args: Mapping[str, Any]) -> str:
    filled = {**_defaults(tool), **args}
    return tool + _canonical({k: v for k, v in filled.items() if k not in SCOPE_ARGS})


def _canonical(value: Mapping[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=list)


@cache
def _defaults_table() -> dict[str, dict[str, Any]]:
    table = {}
    for declaration in registry.declarations():
        function = declaration["function"]
        props = function["parameters"]["properties"]
        table[function["name"]] = {k: s["default"] for k, s in props.items() if "default" in s}
    return table


def _defaults(tool: str) -> dict[str, Any]:
    return _defaults_table().get(tool, {})
