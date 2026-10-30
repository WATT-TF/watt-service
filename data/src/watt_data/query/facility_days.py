"""01(설비×일) 행 고르기와 설비 도구 공용 처리: 대상 행, 결측 설비-일, 근거 필터, coverage, 설비별 순위, notes.

발전량·이용률·정산 도구가 같은 방식으로 행을 고르게 한다. 행이 없는 날은 보간하지 않고 수만 센다.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from .common import Coverage, Usage, ValueRow
from .declaration import ToolCall
from .frames import COL_DATE, COL_FACILITY_ID, Row
from .selection import Period


@dataclass(frozen=True)
class FacilityDays:
    """대상 설비·기간의 행(설비ID·일자 순)과 데이터 기간 안에서 행이 없는 설비-일 수."""

    rows: tuple[Row, ...]
    missing_days: int


def select_rows(
    rows: Sequence[Row], facility_ids: Sequence[str], window: Period | None, periods: Mapping[str, tuple[date, date]]
) -> FacilityDays:
    """`facility_ids`의 `window`(양끝 포함) 행. 설비 데이터 기간 밖 날짜는 행이 없어도 결측으로 세지 않는다."""
    if window is None or not facility_ids:
        return FacilityDays((), 0)
    wanted, lo, hi = set(facility_ids), window.start.isoformat(), window.end.isoformat()
    chosen = [r for r in rows if r.get(COL_FACILITY_ID) in wanted and lo <= r.get(COL_DATE, "") <= hi]
    chosen.sort(key=lambda r: (r[COL_FACILITY_ID], r[COL_DATE]))
    seen: dict[str, set[str]] = {facility_id: set() for facility_id in facility_ids}
    for row in chosen:
        seen[row[COL_FACILITY_ID]].add(row[COL_DATE])
    missing = 0
    for facility_id in facility_ids:
        span = periods.get(facility_id)
        if span is None:
            continue
        first, last = max(span[0], window.start), min(span[1], window.end)
        expected = {(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)}
        missing += len(expected - seen[facility_id])
    return FacilityDays(tuple(chosen), missing)


def filter_facilities(call: ToolCall) -> tuple[str, ...]:
    """근거 filter에 적는 설비: 계산 대상(`members.included`) + 직접 지명했지만 요청 기간에 데이터가 없는 설비.

    지명한 설비는 데이터가 없어도 0행 조회로 남긴다(06 거부 예시와 같은 방식, DEC-20261028-04 4절 "거절 근거").
    그룹 확장(본부·설치유형·생략)으로 들어와 빠진 설비는 적지 않는다. 행 수는 바뀌지 않는다(데이터가 없는 설비라 0행).
    """
    included = call.members.included if call.members else ()
    keep = set(included) | set(call.named)
    order = call.selection.facility_ids if call.selection else tuple(included)
    return tuple(facility_id for facility_id in order if facility_id in keep)


def filter_text(facility_ids: Sequence[str], window: Period | None) -> str:
    """근거(`evidence.filter`)에 쓰는 사람이 읽을 수 있는 조건."""
    ids = ", ".join(facility_ids)
    if window is None:
        return f"설비ID in [{ids}] and 지원 기간과 겹치지 않음"
    return f"설비ID in [{ids}] and {window.start}<=일자<={window.end}"


def facility_coverage(call: ToolCall, has_values: bool) -> Coverage:
    """기간 조회 설비 도구의 coverage. 값이 없으면 none, 기간이 잘렸거나 넣은 설비 중 일부 기간만 데이터가 있으면 partial.

    기간 조회 도구에 한해, 요청 기간에 데이터가 없어 뺀 설비(`members.excluded`) 자체는 coverage를 낮추지 않는다.
    coverage가 유지돼도 최종 status·caveat에는 제외 사실을 반영한다(`members`·`usage`를 보고 caveat 판정이 정한다).
    `list_facilities`는 이 함수를 쓰지 않고, 숫자 없는 설비가 있으면 partial로 둔다.
    """
    if not has_values:
        return "none"
    return "partial" if call.clipped or any(part != "full" for part in call.member_coverage) else "full"


def rank_by_facility(pairs: Sequence[tuple[Row, float]], unit: str, formula: str) -> list[ValueRow]:
    """설비별 합계 내림차순(`rank`). 같으면 설비ID 오름차순. `observed_days` = 그 설비의 값이 있는 날 수."""
    totals: dict[str, float] = defaultdict(float)
    days: dict[str, set[str]] = defaultdict(set)
    for row, value in pairs:
        totals[row[COL_FACILITY_ID]] += value
        days[row[COL_FACILITY_ID]].add(row[COL_DATE])
    ordered = sorted(totals.items(), key=lambda item: (-item[1], item[0]))
    return [
        ValueRow(facility_id, total, unit, formula, facility_id, rank=rank, observed_days=len(days[facility_id]))
        for rank, (facility_id, total) in enumerate(ordered, 1)
    ]


def facility_notes(usage: Usage) -> list[str]:
    """발전량을 쓰는 설비 도구의 공통 안내 문장. 숫자(날짜·배수·건수·0 포함)를 쓰지 않는다.

    답 조립이 notes를 요약에 옮겨도 숫자 추적(요약 숫자 ⊂ figures)이 끊기지 않게 한다. 기간·건수는 `usage`에 있다.
    """
    notes = []
    if usage.unit_corrected_rows:
        notes.append("단위 보정 구간 행은 원본(Wh로 추정)을 kWh로 환산한 보정값이다")
    if usage.zero_days:
        notes.append("발전량이 영으로 기록된 행을 결측으로 보지 않고 포함했다(원인 불명)")
    if usage.missing_days:
        notes.append("발전량 값이 비었거나 행이 없는 설비-일이 있다(보간하지 않음)")
    if usage.clipped:
        notes.append("요청 기간을 제공 데이터 기간으로 잘랐다")
    return notes


def used_facility_ids(included: Sequence[str], rows: Iterable[Row]) -> tuple[str, ...]:
    """`rows`(최종 수치 계산에 쓴 행)에 나온 설비 ID를 넣은 설비 순서로. `Usage.used_facilities` 값.

    기록된 0인 행도 쓴 행이면 기여로 본다. 결측으로 뺀 행은 호출하는 쪽이 `rows`에 넣지 않는다.
    """
    used = {row[COL_FACILITY_ID] for row in rows}
    return tuple(facility_id for facility_id in included if facility_id in used)
