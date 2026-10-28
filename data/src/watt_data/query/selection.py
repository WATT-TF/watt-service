"""호출 범위 정하기: 기간 해석·지원 범위 자르기, 설비 펼침, 계산에 넣을 설비(`members`).

모두 순수 함수다. 설비 목록·데이터 기간은 `frames`가 읽어 넘긴다.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from .common import Coverage, Excluded, Members, ToolError

# 제공 데이터의 지원 범위(발전량 기준). 이 밖은 `refuse`(period_out_of_range) 대상이다
SUPPORTED_START, SUPPORTED_END = date(2023, 11, 1), date(2026, 8, 31)

_DAY = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_MONTH = re.compile(r"^(\d{4})-(\d{2})$")


@dataclass(frozen=True)
class Period:
    """양끝 포함 기간."""

    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1


@dataclass(frozen=True)
class FacilityInfo:
    """00 설비마스터 한 행에서 설비 펼침에 쓰는 값."""

    facility_id: str
    name: str
    project_name: str
    headquarters: str
    install_type: str


@dataclass(frozen=True)
class FacilitySelection:
    """펼친 설비 ID(마스터 순서, 중복 없음)와 설치유형으로 골랐는지(`CAPACITY_FACTOR_SIMPLE` 판정용)."""

    facility_ids: tuple[str, ...]
    install_type_used: bool = False


def parse_day(text: str, *, is_end: bool, field: str) -> date | ToolError:
    """`YYYY-MM-DD` 또는 `YYYY-MM`. 월만 오면 시작은 1일, 끝은 말일."""
    value = str(text).strip()
    try:
        if match := _DAY.match(value):
            return date(int(match[1]), int(match[2]), int(match[3]))
        if match := _MONTH.match(value):
            year, month = int(match[1]), int(match[2])
            last = calendar.monthrange(year, month)[1]
            return date(year, month, last if is_end else 1)
    except ValueError:
        pass
    return ToolError("bad_date", f"{field}: 날짜는 YYYY-MM-DD 또는 YYYY-MM이어야 한다(받은 값 {value!r})", field)


def parse_period(start: str, end: str) -> Period | ToolError:
    first = parse_day(start, is_end=False, field="start_date")
    if isinstance(first, ToolError):
        return first
    last = parse_day(end, is_end=True, field="end_date")
    if isinstance(last, ToolError):
        return last
    if first > last:
        return ToolError("reversed_period", f"시작일 {first}이 종료일 {last}보다 늦다", "start_date")
    return Period(first, last)


def clip(period: Period, lo: date = SUPPORTED_START, hi: date = SUPPORTED_END) -> tuple[Period | None, bool]:
    """지원 범위로 자른 기간과 잘렸는지. 겹치지 않으면 (None, True)."""
    start, end = max(period.start, lo), min(period.end, hi)
    if start > end:
        return None, True
    clipped = Period(start, end)
    return clipped, clipped != period


def overlap(first: date, last: date, period: Period) -> Coverage:
    """데이터 기간 [first, last]가 요청 기간을 덮는 정도(full·partial·none)."""
    if last < period.start or first > period.end:
        return "none"
    return "full" if first <= period.start and last >= period.end else "partial"


def _norm(text: str) -> str:
    return "".join(ch.casefold() for ch in str(text) if ch.isalnum())


def expand_facilities(items: Sequence[str] | None, master: Sequence[FacilityInfo]) -> FacilitySelection | ToolError:
    """설비ID·설비명·사업명·발전본부·설치유형을 설비 ID로 펼친다. 생략하면 전체.

    표기 차이(대소문자·공백·기호)는 무시한다. 알 수 없는 이름은 추정하지 않고 입력 오류로 돌려준다.
    """
    if not items:
        return FacilitySelection(tuple(f.facility_id for f in master))
    chosen: set[str] = set()
    by_type = False
    for item in items:
        key = _norm(item)
        hits = {f.facility_id for f in master if key in (_norm(f.facility_id), _norm(f.name), _norm(f.project_name))}
        groups = {f.facility_id for f in master if key == _norm(f.headquarters)}
        types = {f.facility_id for f in master if key == _norm(f.install_type)}
        if not key or not (hits or groups or types):
            return ToolError(
                "unknown_facility", f"알 수 없는 설비·본부·설치유형: {item!r}", "facility_ids", _choices(master)
            )
        by_type = by_type or bool(types)
        chosen |= hits | groups | types
    return FacilitySelection(tuple(f.facility_id for f in master if f.facility_id in chosen), by_type)


def _choices(master: Sequence[FacilityInfo]) -> tuple[str, ...]:
    ids = [f.facility_id for f in master]
    groups = sorted({f.headquarters for f in master})
    types = sorted({f.install_type for f in master})
    return (*ids, *groups, *types)


def split_members(
    facility_ids: Sequence[str], periods: Mapping[str, tuple[date, date]], window: Period | None
) -> tuple[Members, tuple[Coverage, ...]]:
    """요청 기간에 데이터가 있는 설비와 없는 설비(`excluded`)로 나눈다. 넣은 설비마다 겹침 정도도 돌려준다.

    `window`가 None(지원 범위와 겹치지 않음)이면 전부 제외한다.
    """
    included: list[str] = []
    excluded: list[Excluded] = []
    parts: list[Coverage] = []
    for facility_id in facility_ids:
        span = periods.get(facility_id)
        part = overlap(span[0], span[1], window) if span and window else "none"
        if part == "none":
            excluded.append(Excluded(facility_id, "no_data_in_period"))
        else:
            included.append(facility_id)
            parts.append(part)
    return Members(tuple(included), tuple(excluded)), tuple(parts)
