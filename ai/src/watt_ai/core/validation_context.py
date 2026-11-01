"""검증 재료 조립: 요청 인자(계획의 원래 호출)와 데이터 기간 메타정보 → `TraceContext`(DEC-20261028-04 4절·보완 7).

숫자는 만들지 않고 날짜·설비 ID만 모은다. 데이터 기간은 `Frames`에서 지표·설비별로 계산한다(날짜 목록을 코드에 고정하지 않는다).

- 공통 지원 기간 경계: evidence와 관계없이 인정(`refuse` 도구는 근거 줄을 내지 않는다).
- 설비별 데이터 기간 경계: 이 답의 evidence filter에 나온 설비만.
- 지표 제공 기간 경계: 이 답의 evidence `columns`에 그 열이 있을 때만(발전량만 답했는데 일사 시작일을 인용하지 못하게).
- 각 경계는 바깥 이웃 날짜도 인정한다("2024-03-07부터" = "2024-03-06 이전은 없음").
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from typing import Any

from watt_data.query import metrics as m
from watt_data.query.availability import supported_span
from watt_data.query.common import ToolError
from watt_data.query.frames import Frames
from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START, parse_period

from .planning import PlannedCall
from .trace import TraceContext, facility_pattern


def build_context(answer: Mapping[str, Any], calls: Sequence[PlannedCall], frames: Frames) -> TraceContext:
    known = frozenset(f.facility_id for f in frames.facilities)
    return TraceContext(
        _request_dates(calls), _request_facilities(calls, known), frozenset(_boundaries(answer, frames, known)), known
    )


def _request_dates(calls: Sequence[PlannedCall]) -> frozenset[str]:
    dates: set[str] = set()
    for call in calls:
        start, end = call.args.get("start_date"), call.args.get("end_date")
        if not isinstance(start, str) or not isinstance(end, str):
            continue
        dates.update((start, end))
        period = parse_period(start, end)
        if not isinstance(period, ToolError):
            dates.update(d.isoformat() for d in (period.start, period.end))
    return frozenset(dates)


def _request_facilities(calls: Sequence[PlannedCall], known: frozenset[str]) -> frozenset[str]:
    ids: set[str] = set()
    for call in calls:
        items = call.args.get("facility_ids")
        if isinstance(items, list):
            ids.update(x for x in items if x in known)
    return frozenset(ids)


def _edges(span: tuple[date, date]) -> set[str]:
    first, last = span
    return {d.isoformat() for d in (first, first - timedelta(days=1), last, last + timedelta(days=1))}


def _boundaries(answer: Mapping[str, Any], frames: Frames, known: frozenset[str]) -> Iterable[str]:
    dates = _edges((SUPPORTED_START, SUPPORTED_END))
    evidence = [e for e in answer.get("evidence") or [] if isinstance(e, Mapping)]
    filters = " ".join(e["filter"] for e in evidence if isinstance(e.get("filter"), str))
    for facility in set(facility_pattern(known).findall(filters)) & set(frames.facility_periods):
        dates |= _edges(frames.facility_periods[facility])
    for entry in evidence:
        source, columns = entry.get("source_file"), entry.get("columns")
        if not isinstance(source, str) or not isinstance(columns, list):
            continue
        for metric in m.METRICS.values():
            if metric.column in columns and metric.source == source[:2]:
                span = supported_span(frames, metric.name)
                dates |= _edges(span) if span else set()
    return dates
