"""01(설비×일) 행 고르기: 대상 설비·기간의 행, 행이 없는 설비-일 수, 근거 필터 문장.

발전량·이용률·정산 도구가 같은 방식으로 행을 고르게 한다. 행이 없는 날은 보간하지 않고 수만 센다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from .common import Coverage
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


def filter_text(facility_ids: Sequence[str], window: Period | None) -> str:
    """근거(`evidence.filter`)에 쓰는 사람이 읽을 수 있는 조건."""
    ids = ", ".join(facility_ids)
    if window is None:
        return f"설비ID in [{ids}] and 지원 기간과 겹치지 않음"
    return f"설비ID in [{ids}] and {window.start}<=일자<={window.end}"


def facility_coverage(call: ToolCall, has_values: bool) -> Coverage:
    """설비 도구의 coverage. 값이 없으면 none, 기간이 잘렸거나 넣은 설비 중 일부 기간만 데이터가 있으면 partial.

    데이터가 없어 뺀 설비(`members.excluded`)는 coverage를 낮추지 않는다. 그 설비가 질의 대상인지에 따른
    status·caveat(예: 짧은 이력 설비)는 `members`와 `usage`를 보고 caveat 판정이 정한다.
    """
    if not has_values:
        return "none"
    return "partial" if call.clipped or any(part != "full" for part in call.member_coverage) else "full"
