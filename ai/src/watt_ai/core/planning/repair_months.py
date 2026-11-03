"""계획 바로잡기(`plan_repair`)의 달 규칙과 호출 보조 함수.

named_months       질문이 나열한 달을 한 호출이 두 달 이상 합쳤다 → 달마다 호출. 범위·제외·부분 기간·합계를 물으면 하지 않는다
fill_named_months  같은 지표 호출 한 종류가 나열한 달 일부만 덮었다 → 빠진 달을 채운다(다른 지표끼리 곱하지 않는다)
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from typing import Any, Protocol

from watt_data.query.common import ToolError
from watt_data.query.selection import parse_period

from .base import PlannedCall

PERIOD_TOOLS = frozenset({"get_generation", "get_capacity_factor", "get_settlement", "get_smp", "get_weather"})
Calls = tuple[PlannedCall, ...]
_MONTH = re.compile(r"(?:(\d{4})\s*년\s*)?(\d{1,2})\s*월(?!\s*\d{1,2}\s*일)(?!별|간)")
# 달을 나열한 것이 아닌 표현: 범위·제외·부분 기간
_NOT_A_LIST = re.compile(
    r"부터|까지|~|∼|사이|동안|이후|이전|\d\s*월\s*에서\s*\d|\d\s*월?\s*-\s*\d|제외|빼고|말고|뺀|이외|합계|합산|누적|총|상순|중순|하순|초순|월초|월말"
)


class HasText(Protocol):
    text: str


def _with(call: PlannedCall, **changes: Any) -> PlannedCall:
    return replace(call, args={**call.args, **changes})


def _without(call: PlannedCall, *names: str) -> PlannedCall:
    return replace(call, args={k: v for k, v in call.args.items() if k not in names})


def _span(call: PlannedCall) -> tuple[date, date] | None:
    start, end = call.args.get("start_date"), call.args.get("end_date")
    if not isinstance(start, str) or not isinstance(end, str):
        return None
    period = parse_period(start, end)
    return None if isinstance(period, ToolError) else (period.start, period.end)


def _dedupe(calls: Sequence[PlannedCall]) -> Calls:
    seen: list[PlannedCall] = []
    for call in calls:
        if not any(call.tool == s.tool and dict(call.args) == dict(s.args) for s in seen):
            seen.append(call)
    return tuple(seen)


def _named_months(text: str) -> list[tuple[int, int]]:
    if _NOT_A_LIST.search(text):
        return []
    year, found = None, []
    for match in _MONTH.finditer(text):
        year = int(match.group(1)) if match.group(1) else year
        month = int(match.group(2))
        if year is not None and 1 <= month <= 12 and (year, month) not in found:
            found.append((year, month))
    return found if len(found) >= 2 else []


def _inside(span: tuple[date, date], months: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    low, high = (span[0].year, span[0].month), (span[1].year, span[1].month)
    return [m for m in months if low <= m <= high]


def _for_month(call: PlannedCall, month: tuple[int, int]) -> PlannedCall:
    text = f"{month[0]:04d}-{month[1]:02d}"
    return _with(call, start_date=text, end_date=text)


def _whole_months(span: tuple[date, date]) -> bool:
    following = date(span[1].year + span[1].month // 12, span[1].month % 12 + 1, 1)
    return span[0].day == 1 and (following - span[1]).days == 1


def named_months(ctx: HasText, calls: Calls) -> Calls:
    months = _named_months(ctx.text)
    if not months:
        return calls
    result: list[PlannedCall] = []
    for call in calls:
        span = _span(call) if call.tool in PERIOD_TOOLS else None
        inside = _inside(span, months) if span and _whole_months(span) else []
        result += [_for_month(call, m) for m in inside] if len(inside) >= 2 else [call]
    return _dedupe(result)


def fill_named_months(ctx: HasText, calls: Calls) -> Calls:
    months = _named_months(ctx.text)
    period = [(c, s) for c in calls if c.tool in PERIOD_TOOLS and (s := _span(c))]
    kinds = {
        (c.tool, tuple(sorted((k, str(v)) for k, v in c.args.items() if k not in ("start_date", "end_date"))))
        for c, _ in period
    }
    if not months or len(kinds) != 1 or not all(_one_month(s) for _, s in period):
        return calls
    covered = {m for _, s in period for m in _inside(s, months)}
    return _dedupe([*calls, *(_for_month(period[0][0], m) for m in months if m not in covered)])


def _one_month(span: tuple[date, date]) -> bool:
    return (span[0].year, span[0].month) == (span[1].year, span[1].month) and _whole_months(span)
