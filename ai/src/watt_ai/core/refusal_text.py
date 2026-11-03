"""거부 사유·대안 문장(DEC-20261027-03 "거부 대안 문장"). 대안은 제공 데이터의 메타정보에서만 만든다.

대안은 구체적인 쪽부터 고른다: 미지원 항목 → 지명 설비 데이터 기간 → 지표 제공 기간 → 공통 지원 기간.
숫자는 기간 날짜만 쓰고, `Refusal.requested`(요청 원문 요약)는 옮기지 않는다.
지표 제공 기간은 그 열이 이 답의 evidence에 있을 때만 인용한다(숫자 추적 기준, DEC-20261028-04 보완 7).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from watt_data.query import metrics as m
from watt_data.query.availability import supported_span
from watt_data.query.common import ToolError, ToolResult
from watt_data.query.frames import Frames
from watt_data.query.records import Refusal
from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START, named_facilities, parse_period

from .execution import ExecutedCall
from .summary_format import korean_date

ITEM_NOT_IN_DATA = "item_not_in_data"
PERIOD_OUT_OF_RANGE = "period_out_of_range"
_REASONS = {
    ITEM_NOT_IN_DATA: "요청한 항목은 제공 데이터에 없어 답할 수 없습니다.",
    PERIOD_OUT_OF_RANGE: "요청한 기간은 제공 데이터 기간 밖이라 답할 수 없습니다.",
}
_DEFAULT_REASON = "요청한 조건에 해당하는 값이 제공 데이터에 없어 답할 수 없습니다."
_SOURCE_NAMES = {m.GENERATION: "발전량", m.WEATHER: "기상", m.SMP: "SMP"}
_FACILITY_INFO = "설비 정보"


def refusal_reason(executed: Sequence[ExecutedCall]) -> str:
    refusal = _refusal(executed)
    if refusal is not None:
        return _REASONS[refusal.reason]
    return _REASONS[PERIOD_OUT_OF_RANGE] if _requests_outside_support(executed) else _DEFAULT_REASON


def refusal_alternative(executed: Sequence[ExecutedCall], evidence: Sequence[Mapping[str, Any]], frames: Frames) -> str:
    refusal = _refusal(executed)
    if refusal is not None and refusal.reason == ITEM_NOT_IN_DATA:
        return _items_sentence(refusal)
    return (
        _facility_sentence(executed, evidence, frames)
        or _metric_sentence(executed, evidence, frames)
        or _span_sentence("제공 데이터", SUPPORTED_START, SUPPORTED_END)
    )


def _refusal(executed: Sequence[ExecutedCall]) -> Refusal | None:
    results = (item.result for item in executed if isinstance(item.result, ToolResult))
    return next((r.refusal for r in results if r.refusal is not None), None)


def _requested(item: ExecutedCall) -> tuple[date, date] | None:
    start, end = item.call.args.get("start_date"), item.call.args.get("end_date")
    if not isinstance(start, str) or not isinstance(end, str):
        return None
    period = parse_period(start, end)
    return None if isinstance(period, ToolError) else (period.start, period.end)


def _outside(requested: tuple[date, date] | None, span: tuple[date, date]) -> bool:
    return requested is not None and (requested[1] < span[0] or requested[0] > span[1])


def _requests_outside_support(executed: Sequence[ExecutedCall]) -> bool:
    return any(_outside(_requested(item), (SUPPORTED_START, SUPPORTED_END)) for item in executed)


def _span_sentence(subject: str, start: date, end: date) -> str:
    return (
        f"{subject}는 {korean_date(start)}부터 {korean_date(end)}까지 조회할 수 있으니 이 기간으로 다시 조회해 보세요."
    )


def _items_sentence(refusal: Refusal) -> str:
    sources = {m.METRICS[item.name].source for item in refusal.items if item.name in m.METRICS}
    names = [name for source, name in _SOURCE_NAMES.items() if source in sources]
    return f"제공 데이터에서는 {'·'.join([*names, _FACILITY_INFO])} 항목을 조회할 수 있습니다."


def _facility_sentence(
    executed: Sequence[ExecutedCall], evidence: Sequence[Mapping[str, Any]], frames: Frames
) -> str | None:
    """요청 기간이 공통 지원 기간 안인데 지명 설비의 데이터 기간 밖이면 그 설비 기간을 안내한다.

    그 설비가 이 답의 evidence에 있을 때만 인용한다(숫자 추적 기준). 기상·SMP 조회는 설비를 쓰지 않아 해당하지 않는다.
    """
    filters = " ".join(e["filter"] for e in evidence if isinstance(e.get("filter"), str))
    for item in executed:
        requested, facilities = _requested(item), item.call.args.get("facility_ids")
        if _outside(requested, (SUPPORTED_START, SUPPORTED_END)) or not isinstance(facilities, list):
            continue
        named = named_facilities(facilities, frames.facilities)  # LLM은 ID 대신 설비명을 쓰기도 한다
        for facility in () if isinstance(named, ToolError) else named:
            span = frames.facility_periods.get(facility)
            if span and facility in filters and _outside(requested, span):
                return _span_sentence(f"{facility} 데이터", *span)
    return None


def _metric_sentence(
    executed: Sequence[ExecutedCall], evidence: Sequence[Mapping[str, Any]], frames: Frames
) -> str | None:
    """요청 기간이 공통 지원 기간 안인데 지표 제공 기간 밖이면 그 지표 기간을 안내한다."""
    columns = {c for e in evidence if isinstance(e.get("columns"), list) for c in e["columns"]}
    for item in executed:
        requested = _requested(item)
        if not isinstance(item.result, ToolResult) or _outside(requested, (SUPPORTED_START, SUPPORTED_END)):
            continue
        for name in item.result.usage.metrics:
            metric = m.METRICS.get(name)
            span = supported_span(frames, name) if metric is not None and metric.column in columns else None
            if span and _outside(requested, span):
                return _span_sentence(f"{name} 데이터", *span)
    return None
