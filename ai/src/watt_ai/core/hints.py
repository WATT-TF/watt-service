"""결정론적 헬퍼: 설비 별칭 → 설비 ID, 질문 속 기간 표현 → 시작·끝 날짜.

규칙 해석기(예비 경로)와 LLM 계획(주 경로)의 힌트·인자 검증이 같이 쓴다(DEC-20261027-03).
모두 순수 함수다. 설비마스터(00) 행은 호출하는 쪽이 읽어 넘긴다. 공개 질문 문구에 맞춘 예외는 두지 않는다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from types import MappingProxyType

_SEPARATORS = re.compile(r"[\s\-_#·ㆍ,./()\[\]{}]+")
_DATE = re.compile(r"(20\d{2})\s*(?:년|[-/.])\s*(\d{1,2})\s*(?:월|[-/.])?\s*(\d{1,2})?\s*(?:일)?")
_YEAR = re.compile(r"20\d{2}\s*년?")
_DAY_MARK = re.compile(r"\d{1,2}\s*일")
_UNIT_NUMBER = re.compile(r"#?\s*(\d+)")


def compact(value: str) -> str:
    """비교용 정규화: NFKC·대소문자 무시·공백과 구분 기호 제거."""
    return _SEPARATORS.sub("", unicodedata.normalize("NFKC", value).casefold())


@dataclass(frozen=True)
class FacilityAliases:
    """정규화한 별칭 → 설비 ID, 설비 ID → 표시 이름."""

    aliases: Mapping[str, str]
    names: Mapping[str, str]

    def __post_init__(self) -> None:
        object.__setattr__(self, "aliases", MappingProxyType(dict(self.aliases)))
        object.__setattr__(self, "names", MappingProxyType(dict(self.names)))


def build_aliases(rows: Iterable[Mapping[str, str | None]]) -> FacilityAliases:
    """설비마스터 행(`설비ID`·`사업현황_사업명`·`발전설비명_원본`)에서 별칭표를 만든다."""
    aliases: dict[str, str] = {}
    names: dict[str, str] = {}
    for row in rows:
        facility_id = (row.get("설비ID") or "").strip()
        if not facility_id:
            continue
        display = (row.get("사업현황_사업명") or row.get("발전설비명_원본") or facility_id).strip()
        names[facility_id] = display
        candidates = {
            facility_id,
            row.get("발전설비명_원본") or "",
            row.get("사업현황_사업명") or "",
            display.replace("태양광", ""),
        }
        for candidate in candidates:
            key = compact(candidate)
            if key:
                aliases[key] = facility_id
        # "보령 #3"·"3호기"처럼 사람이 쓰는 형태
        match = _UNIT_NUMBER.search(display)
        if match:
            number = match.group(1)
            for candidate in (f"보령{number}", f"보령{number}호기", f"보령#{number}"):
                aliases[compact(candidate)] = facility_id
    return FacilityAliases(aliases, names)


def resolve_facilities(question: str, table: FacilityAliases) -> tuple[str, ...]:
    """질문에 나온 설비 ID 후보를 처음 나온 순서로 낸다. 같은 위치면 긴 별칭이 먼저다."""
    normalized = compact(question)

    def order(alias: str) -> tuple[int, int]:
        position = normalized.find(alias)
        return (position if position >= 0 else len(normalized), -len(alias))

    found: list[str] = []
    for alias in sorted(table.aliases, key=order):
        if alias and alias in normalized:
            facility_id = table.aliases[alias]
            if facility_id not in found:
                found.append(facility_id)
    return tuple(found)


@dataclass(frozen=True)
class PeriodHint:
    """질문에서 읽은 기간. 날짜 표현이 없으면 둘 다 None, 있을 수 없는 날짜면 `error="invalid_date"`."""

    start: date | None = None
    end: date | None = None
    error: str | None = None


def _month_end(day: date) -> date:
    first_next = date(day.year + 1, 1, 1) if day.month == 12 else date(day.year, day.month + 1, 1)
    return first_next - timedelta(days=1)


def parse_period(question: str) -> PeriodHint:
    """`2025년 8월`·`2025-08-15`·`2024년` 같은 표현을 기간으로 바꾼다.

    여러 날짜가 있으면 가장 이른 날 ~ 가장 늦은 날. 마지막 표현이 월까지만이고 질문에 `N일`이 없으면 끝을 그 달 말일로 둔다.
    날짜 없이 연도가 하나만 있으면 그해 전체다.
    """
    text = unicodedata.normalize("NFKC", question)
    matches = _DATE.findall(text)
    parsed: list[date] = []
    for year, month, day in matches:
        try:
            parsed.append(date(int(year), int(month), int(day or 1)))
        except ValueError:
            return PeriodHint(error="invalid_date")
    if not parsed:
        years = _YEAR.findall(text)
        if len(years) == 1:
            year = int(years[0][:4])
            return PeriodHint(date(year, 1, 1), date(year, 12, 31))
        return PeriodHint()
    start, end = min(parsed), max(parsed)
    if not matches[-1][2] and not _DAY_MARK.search(text):
        end = _month_end(end)
    return PeriodHint(start, end)


def outside(start: date, end: date, lo: date, hi: date) -> bool:
    """기간이 지원 범위 [lo, hi]와 전혀 겹치지 않는지."""
    return end < lo or start > hi


def clamp(start: date, end: date, lo: date, hi: date) -> tuple[date, date]:
    """기간을 지원 범위 [lo, hi] 안으로 자른다(겹치는지는 `outside`로 먼저 본다)."""
    return max(start, lo), min(end, hi)
