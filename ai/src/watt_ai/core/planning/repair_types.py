"""계획 바로잡기(`plan_repair`)의 설치유형 규칙. 설치유형 이름은 00 마스터에서 온다. 값을 계산하지 않는다.

fill_install_types  질문이 설치유형 둘 이상을 비교 어휘와 함께 말하는데, 설비 값 호출이 그중 한 유형만 `facility_ids`로 넣었다
                    → 빠진 유형마다 같은 호출을 더한다(두 호출의 차·비율은 `derived`가 낸다).
                    호출이 설비 ID로 범위를 넣었거나, 질문이 제외를 말하거나, 유형 하나만 말하면 하지 않는다
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Protocol

from .repair_months import Calls, _dedupe, _with

_COMPARE = re.compile(r"대비|비교|차이|보다")
_EXCLUDE = re.compile(r"제외|빼고|말고|뺀|이외")
_FACILITY_TOOLS = frozenset({"get_generation", "get_capacity_factor", "get_settlement"})
_SUFFIX = "형"


class TypeContext(Protocol):
    text: str
    install_types: frozenset[str]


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
    named = mentioned_types(ctx.text, ctx.install_types)
    if len(named) < 2 or not _COMPARE.search(ctx.text) or _EXCLUDE.search(ctx.text):
        return calls
    typed = [c for c in calls if c.tool in _FACILITY_TOOLS and _one_type(c.args.get("facility_ids"), named)]
    if not typed:
        return calls
    covered = {c.args["facility_ids"][0] for c in typed}
    added = [_with(c, facility_ids=[name]) for c in typed for name in named if name not in covered]
    return _dedupe([*calls, *added])


def _one_type(given: object, named: list[str]) -> bool:
    return isinstance(given, list) and len(given) == 1 and given[0] in named
