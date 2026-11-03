"""계획 바로잡기(`plan_repair`)의 설치유형 규칙. 설치유형과 그 설비는 00 마스터에서 온다. 값을 계산하지 않는다.

fill_install_types  질문이 설치유형 둘 이상을 비교 어휘와 함께 말할 때, 설비 값 호출을
                    - 비교하는 유형들을 한 호출에 합쳤으면(유형 이름 여러 개, 또는 그 유형들의 설비 ID 합과 정확히 같은 ID 목록) → 유형마다 나눈다
                    - 그중 한 유형만 넣었으면 → 빠진 유형마다 같은 호출을 더한다
                    두 호출의 차·비율은 `derived`가 낸다. 질문이 제외를 말하거나 유형 하나만 말하면, 그 밖의 설비 범위면 하지 않는다
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any, Protocol

from .base import PlannedCall
from .repair_months import Calls, _dedupe, _with

_COMPARE = re.compile(r"대비|비교|차이|보다")
_EXCLUDE = re.compile(r"제외|빼고|말고|뺀|이외")
_FACILITY_TOOLS = frozenset({"get_generation", "get_capacity_factor", "get_settlement"})
_SUFFIX = "형"


class TypeContext(Protocol):
    text: str
    type_members: Mapping[str, frozenset[str]]


def mentioned_types(text: str, install_types: Iterable[str]) -> list[str]:
    """질문이 말한 설치유형(이름 또는 "형"을 뗀 줄기, 질문 속 순서)."""
    found = []
    for name in install_types:
        stem = name.removesuffix(_SUFFIX) or name
        match = re.search(re.escape(stem), text)
        if match:
            found.append((match.start(), name))
    return [name for _, name in sorted(found)]


def fill_install_types(ctx: TypeContext, calls: Calls) -> Calls:
    named = mentioned_types(ctx.text, ctx.type_members)
    if len(named) < 2 or not _COMPARE.search(ctx.text) or _EXCLUDE.search(ctx.text):
        return calls
    split: list[PlannedCall] = []
    for call in calls:
        types = _merged_types(call, named, ctx.type_members) if call.tool in _FACILITY_TOOLS else None
        split += [_with(call, facility_ids=[name]) for name in types] if types else [call]
    typed = [c for c in split if c.tool in _FACILITY_TOOLS and _one_type(c.args.get("facility_ids"), named)]
    if not typed:
        return calls
    covered = {c.args["facility_ids"][0] for c in typed}
    added = [_with(c, facility_ids=[name]) for c in typed for name in named if name not in covered]
    return _dedupe([*split, *added])


def _merged_types(call: PlannedCall, named: list[str], members: Mapping[str, frozenset[str]]) -> list[str] | None:
    """한 호출에 합친 비교 유형들(질문 순서). 합친 것이 아니면 None."""
    given: Any = call.args.get("facility_ids")
    if not isinstance(given, list) or len(given) < 2:
        return None
    if set(given) <= set(named):
        return [name for name in named if name in given]
    covering = [name for name in named if members.get(name, frozenset()) & set(given)]
    union = set().union(*(members[name] for name in covering)) if covering else set()
    return covering if len(covering) >= 2 and set(given) == union else None


def _one_type(given: object, named: list[str]) -> bool:
    return isinstance(given, list) and len(given) == 1 and given[0] in named
