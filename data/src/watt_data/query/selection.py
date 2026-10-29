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
# 하이픈처럼 보이는 문자: U+2010~2015(하이픈·줄바꿈 없는 하이픈·figure dash·en dash·em dash·가로줄), U+2212(마이너스), U+FE63(작은 하이픈), U+FF0D(전각 하이픈)
_HYPHENS = str.maketrans(dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe63\uff0d"), "-"))


def normalize_hyphens(text: str) -> str:
    """날짜에 쓰인 하이픈 모양 문자를 일반 하이픈으로 바꾼다. 날짜 인자(start_date·end_date)에만 쓴다."""
    return text.translate(_HYPHENS)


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
    value = normalize_hyphens(str(text).strip())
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


@dataclass(frozen=True)
class ItemMatch:
    """`facility_ids` 인자 항목 하나가 가리키는 설비. 직접 지명(설비ID·설비명·사업명)과 그룹(본부·설치유형)을 나눈다."""

    item: str
    named: frozenset[str]
    by_headquarters: frozenset[str]
    by_type: frozenset[str]


def match_items(items: Sequence[str] | None, master: Sequence[FacilityInfo]) -> tuple[ItemMatch, ...] | ToolError:
    """인자 항목마다 매칭 결과. 생략하면 빈 값(= 전체를 그룹으로 고름). 알 수 없는 이름은 입력 오류.

    표기 차이(대소문자·공백·기호)는 무시한다. 펼친 뒤에는 출처가 남지 않으므로(`expand_facilities`)
    직접 지명과 그룹 확장을 구별해야 하는 판정(DEC-20261028-04 2절)은 이 결과를 쓴다.
    """
    matches = []
    for item in items or ():
        key = _norm(item)
        named = {f.facility_id for f in master if key in (_norm(f.facility_id), _norm(f.name), _norm(f.project_name))}
        groups = {f.facility_id for f in master if key == _norm(f.headquarters)}
        types = {f.facility_id for f in master if key == _norm(f.install_type)}
        if not key or not (named or groups or types):
            return ToolError(
                "unknown_facility", f"알 수 없는 설비·본부·설치유형: {item!r}", "facility_ids", _choices(master)
            )
        matches.append(ItemMatch(item, frozenset(named), frozenset(groups), frozenset(types)))
    return tuple(matches)


def named_facilities(items: Sequence[str] | None, master: Sequence[FacilityInfo]) -> tuple[str, ...] | ToolError:
    """사용자가 직접 지명한 설비 ID(마스터 순서). 본부·설치유형으로 들어온 설비와 인자 생략(전체)은 넣지 않는다.

    같은 설비가 직접 지명과 그룹 둘 다로 들어오면 직접 지명이다.
    """
    matches = match_items(items, master)
    if isinstance(matches, ToolError):
        return matches
    named = set().union(*(x.named for x in matches))
    return tuple(f.facility_id for f in master if f.facility_id in named)


def expand_facilities(items: Sequence[str] | None, master: Sequence[FacilityInfo]) -> FacilitySelection | ToolError:
    """설비ID·설비명·사업명·발전본부·설치유형을 설비 ID로 펼친다. 생략하면 전체.

    표기 차이(대소문자·공백·기호)는 무시한다. 알 수 없는 이름은 추정하지 않고 입력 오류로 돌려준다.
    """
    if not items:
        return FacilitySelection(tuple(f.facility_id for f in master))
    matches = match_items(items, master)
    if isinstance(matches, ToolError):
        return matches
    chosen = set().union(*(x.named | x.by_headquarters | x.by_type for x in matches))
    by_type = any(x.by_type for x in matches)
    return FacilitySelection(tuple(f.facility_id for f in master if f.facility_id in chosen), by_type)


def is_short_history(span: tuple[date, date] | None) -> bool:
    """데이터 기간이 공통 지원 범위 전체를 덮지 않는 설비(설비 ID가 아니라 데이터 기간으로 판정).

    데이터가 아예 없는 설비(`span is None`)는 원인을 알 수 없어 짧은 이력이 아니다(DEC-20261028-04 보완,
    2026-10-29 어채은·이주영 합의). `list_facilities`와 판정기(`judgement`)가 이 함수 하나를 쓴다.
    """
    return span is not None and overlap(span[0], span[1], Period(SUPPORTED_START, SUPPORTED_END)) != "full"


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
