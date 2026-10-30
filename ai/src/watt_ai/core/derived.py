"""파생 수치(절대차·비율) — 수치 매칭 정책 v0.5 M3, 쟁점 F.

계산은 data 순수 함수(`common.difference`·`common.ratio`)가 한다. 이 모듈은 어떤 두 값을 짝지을지만 정한다.

발동 조건(질의 문구와 무관한 일반 규칙):
- "같은 종류 호출" = 도구가 같고, 기간·설비(`start_date`·`end_date`·`facility_ids`)를 뺀 나머지 인자가 기본값까지
  모두 같은 호출(`value_basis`·`aggregation`·`metric` 포함). 그런 호출이 **정확히 2개**이고 기간 또는 설비가 다를 때만 낸다.
- 각 호출의 합계 값 1개(설비·순위가 없는 첫 값 행, 단위 `일` 제외)끼리만 계산한다. 이름·단위가 같아야 한다.
- 차는 절댓값 |b − a| 하나, 비율은 양방향 b ÷ a·a ÷ b(단위 `배`). 분모가 0이면 그 방향 비율만 뺀다. °C는 비율을 내지 않는다.
- a = 계획 순서상 앞 호출. 파생 figure의 설비·기간은 null이다(두 근거에 걸친 값이라 한 근거 범위에 넣지 않는다).
  `source_ref`는 뒤 호출 값의 근거 줄, 두 호출은 `name`·`formula`에 적는다.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Mapping, Sequence
from functools import cache
from typing import Any

from watt_data.query import registry
from watt_data.query.common import ToolResult, ValueRow, difference, ratio

from .execution import ExecutedCall
from .figures import Figure

SCOPE_ARGS = frozenset({"start_date", "end_date", "facility_ids"})
RATIO_UNIT = "배"
NO_RATIO_UNITS = frozenset({"°C"})
DAY_UNIT = "일"


def derived_figures(executed: Sequence[ExecutedCall], offsets: Sequence[int]) -> list[Figure]:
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
        figures += _pair(first, second, offsets[indexes[1]])
    return figures


def _pair(first: ExecutedCall, second: ExecutedCall, offset_b: int) -> list[Figure]:
    a, b = _summary_row(first), _summary_row(second)
    if a is None or b is None or (a.label, a.unit) != (b.label, b.unit):
        return []
    assert a.value is not None and b.value is not None
    ref = offset_b + (getattr(b, "evidence", None) or 0)
    span_a, span_b = _describe(first), _describe(second)
    gap = difference(a.value, b.value)
    figures = []
    if gap is not None:
        name, formula = f"{a.label} 절대차({span_a} vs {span_b})", f"|({span_b}) − ({span_a})| of {a.formula}"
        figures.append(Figure(name, abs(gap), a.unit, formula, None, None, None, ref))
    if a.unit in NO_RATIO_UNITS:
        return figures
    for top, bottom, top_span, bottom_span in ((b, a, span_b, span_a), (a, b, span_a, span_b)):
        value = ratio(bottom.value, top.value)
        if value is not None:
            name = f"{a.label} 비율({top_span} ÷ {bottom_span})"
            formula = f"({top_span}) ÷ ({bottom_span}) of {a.formula}"
            figures.append(Figure(name, value, RATIO_UNIT, formula, None, None, None, ref))
    return figures


def _summary_row(item: ExecutedCall) -> ValueRow | None:
    """호출의 합계 값 1개: 설비·순위가 없는 첫 값 행(일수 행 제외)."""
    result = item.result
    if not isinstance(result, ToolResult):
        return None
    for row in result.values:
        if row.value is not None and row.facility_id is None and row.rank is None and row.unit != DAY_UNIT:
            return row
    return None


def _describe(item: ExecutedCall) -> str:
    args = item.call.args
    facilities = args.get("facility_ids")
    who = f" {'·'.join(map(str, facilities))}" if facilities else ""
    return f"{args.get('start_date')}~{args.get('end_date')}{who}"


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
