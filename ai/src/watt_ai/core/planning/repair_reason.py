"""계획 바로잡기(`plan_repair`)의 원인 규칙. 질문의 일반 어휘(이유·원인·왜)와 호출 모양만 보고, 값을 계산하지 않는다.

add_reason_weather  질문이 이유를 묻고, 설비 실적·효율 호출 같은 종류 둘이 서로 다른 기간을 비교한다
                    → 두 기간마다 기상 비교 호출(`REASON_WEATHER`)을 더한다. 이미 그 기간의 그 기상 호출이 있으면 더하지 않는다.
                    원인 문장은 `core.interpretation`이 이 값들의 크고 작음만 보고 "추정"으로 쓴다(06 `interpretation`).
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from typing import Protocol

from .base import PlannedCall
from .repair_months import Calls, _span

WEATHER = "get_weather"
# 이유를 묻는 어휘. "설명"·"근거"는 "기상으로 설명"처럼 기상 값 자체를 묻는 질문에도 쓰여 뺀다
ASKS_REASON = re.compile(r"이유|원인|왜")
# 설비 실적·효율 비교 호출(기상·SMP 비교는 원인 기상을 더하지 않는다)
_PERFORMANCE_TOOLS = frozenset({"get_generation", "get_capacity_factor", "get_settlement"})
# 원인 비교에 쓰는 기상 항목과 집계. 기온은 모듈 효율, 전운량·강수는 날씨가 달랐는지 보여 준다
REASON_WEATHER = (("평균기온", "mean"), ("최고기온", "mean"), ("평균전운량", "mean"), ("강수량", "sum"))
_SCOPE_ARGS = frozenset({"start_date", "end_date", "facility_ids"})


class HasText(Protocol):
    text: str


def _kind(call: PlannedCall) -> tuple[str, tuple[tuple[str, str], ...]]:
    return call.tool, tuple(sorted((k, repr(v)) for k, v in call.args.items() if k not in _SCOPE_ARGS))


def compared_spans(calls: Sequence[PlannedCall]) -> list[tuple[date, date]]:
    """설비 실적·효율 호출 중 같은 종류가 정확히 둘이고 기간이 다르면 그 두 기간(계획 순서). 아니면 빈 목록."""
    groups: dict[tuple[str, tuple[tuple[str, str], ...]], list[tuple[date, date]]] = defaultdict(list)
    for call in calls:
        span = _span(call)
        if call.tool in _PERFORMANCE_TOOLS and span:
            groups[_kind(call)].append(span)
    pairs = [spans for spans in groups.values() if len(spans) == 2 and spans[0] != spans[1]]
    return pairs[0] if len(pairs) == 1 else []


def add_reason_weather(ctx: HasText, calls: Calls) -> Calls:
    if not ASKS_REASON.search(ctx.text):
        return calls
    spans = compared_spans(calls)
    if not spans:
        return calls
    have = {(c.args.get("metric"), _span(c)) for c in calls if c.tool == WEATHER}
    added = [
        PlannedCall(
            WEATHER,
            {
                "metric": metric,
                "aggregation": aggregation,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
            },
        )
        for start, end in spans
        for metric, aggregation in REASON_WEATHER
        if (metric, (start, end)) not in have
    ]
    return (*calls, *added)
