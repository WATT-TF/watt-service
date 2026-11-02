"""대상 설비와 설비-기간 집계 — v2 2-6 규칙.

- 대상 설비 = 보고서 종료일까지 01 첫 기록이 있는 설비. 기간 안에 행이 없어도 빼지 않는다. 가동 설비 수가 아니다.
- 첫 기록일 이전 날짜는 누락으로 세지 않는다. 행이 없는 날은 보간하지 않는다(README 66행).
- 용량 = 종료일 이하 마지막 01 기록의 `설비용량_kW`와 그 기록일. 00 마스터의 현재 용량·변경이력은 쓰지 않는다.
- 발전량 합계는 일별 값의 합(README 60행). 빈 발전량은 0으로 합계에 넣고 0 기록으로 센다(README 66행).
- 평균 이용률 = 01 `이용률` 열의 설비-일 단순평균 × 100(README 61행, 채점 도구 `get_capacity_factor`와 같은 방식).
  빈 이용률은 평균에서 뺀다.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .errors import ReportRequestError
from .inputs import GenRecord, ReportData
from .period import Window

GenIndex = dict[tuple[str, date], GenRecord]


@dataclass(frozen=True)
class FacilityState:
    """종료일 기준 설비 상태."""

    facility_id: str
    name: str
    hq: str
    first_day: date
    capacity_kw: Decimal | None
    capacity_day: date


@dataclass(frozen=True)
class FacilityPeriod:
    """설비 하나의 기간 집계."""

    facility_id: str
    expected: tuple[date, ...]  # 기간 안이면서 첫 기록일 이후인 날짜
    rows: tuple[GenRecord, ...]

    @property
    def missing(self) -> tuple[date, ...]:
        seen = {r.day for r in self.rows}
        return tuple(d for d in self.expected if d not in seen)

    @property
    def zero_rows(self) -> tuple[GenRecord, ...]:
        return tuple(r for r in self.rows if r.kwh is None or r.kwh == 0)

    @property
    def generation_kwh(self) -> Decimal:
        return sum((r.kwh or Decimal(0) for r in self.rows), Decimal(0))

    @property
    def capacity_factor_pct(self) -> Decimal | None:
        values = [r.utilization for r in self.rows if r.utilization is not None]
        return sum(values, Decimal(0)) / len(values) * 100 if values else None


def gen_index(data: ReportData) -> GenIndex:
    """(설비, 날짜) → 01 행. 중복은 입력 검사가 막으므로 여기서는 먼저 나온 행을 둔다."""
    index: GenIndex = {}
    for row in data.generation:
        index.setdefault((row.facility_id, row.day), row)
    return index


def first_days(data: ReportData) -> dict[str, date]:
    first: dict[str, date] = {}
    for row in data.generation:
        if row.facility_id not in first or row.day < first[row.facility_id]:
            first[row.facility_id] = row.day
    return first


def report_facilities(data: ReportData, requested: Sequence[str] | None = None) -> tuple[FacilityState, ...]:
    """`data`(종료일로 자른 것)에서 대상 설비. 순서는 00 마스터 순서. `requested`는 그 안의 부분집합만 받는다."""
    if data.until is None:
        raise ValueError("종료일로 자른 자료(cut)만 받는다")
    first = first_days(data)
    last: dict[str, GenRecord] = {}
    for row in data.generation:
        if row.capacity_kw is not None and (row.facility_id not in last or row.day > last[row.facility_id].day):
            last[row.facility_id] = row
    states = []
    for meta in data.facilities:
        if meta.facility_id not in first:
            continue
        cap = last.get(meta.facility_id)
        states.append(
            FacilityState(
                facility_id=meta.facility_id,
                name=meta.name,
                hq=meta.hq,
                first_day=first[meta.facility_id],
                capacity_kw=cap.capacity_kw if cap else None,
                capacity_day=cap.day if cap else first[meta.facility_id],
            )
        )
    if not requested:
        return tuple(states)
    wanted = list(dict.fromkeys(requested))
    known = {s.facility_id for s in states}
    unknown = [f for f in wanted if f not in known]
    if unknown:
        raise ReportRequestError(
            "facility_invalid", f"종료일 {data.until.isoformat()}까지 기록이 없는 설비: {', '.join(unknown)}"
        )
    return tuple(s for s in states if s.facility_id in set(wanted))


def eligible_on(states: Iterable[FacilityState], day: date) -> tuple[str, ...]:
    """그날 첫 기록이 이미 있는 설비(일별 표의 기대 설비 수)."""
    return tuple(s.facility_id for s in states if s.first_day <= day)


def facility_period(index: GenIndex, state: FacilityState, window: Window) -> FacilityPeriod:
    expected = tuple(d for d in window.dates() if d >= state.first_day)
    rows = tuple(index[(state.facility_id, d)] for d in expected if (state.facility_id, d) in index)
    return FacilityPeriod(state.facility_id, expected, rows)


def rows_for(index: GenIndex, facility_ids: Iterable[str], window: Window) -> tuple[GenRecord, ...]:
    """기간 안 대상 설비의 01 행(날짜·설비 순)."""
    ids = tuple(facility_ids)
    return tuple(index[(f, d)] for d in window.dates() for f in ids if (f, d) in index)


def capacity_changes(index: GenIndex, states: Iterable[FacilityState], window: Window) -> list[dict]:
    """기간 안에서 01 용량 값이 그 설비의 직전 기록과 다른 날(사유는 판단하지 않는다). 직전 기록은 기간 앞일 수 있다."""
    changes = []
    for state in states:
        previous: Decimal | None = None
        rows = sorted((r for (f, _), r in index.items() if f == state.facility_id), key=lambda r: r.day)
        for row in rows:
            if row.day > window.end:
                break
            if row.capacity_kw is None:
                continue
            if previous is not None and row.capacity_kw != previous and window.contains(row.day):
                changes.append(
                    {"facility_id": state.facility_id, "date": row.day, "from": previous, "to": row.capacity_kw}
                )
            previous = row.capacity_kw
    return sorted(changes, key=lambda c: (c["date"], c["facility_id"]))
