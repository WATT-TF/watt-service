"""결정론적 헬퍼: 질문 속 기간 표현 → 시작·끝 날짜(순수 함수). `hints`가 다시 내보낸다."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

_DATE = re.compile(r"(20\d{2})\s*(?:년|[-/.])\s*(\d{1,2})\s*(?:월|[-/.])?\s*(\d{1,2})?\s*(?:일)?")
_YEAR = re.compile(r"20\d{2}\s*년?")
_DAY_MARK = re.compile(r"\d{1,2}\s*일")
_HALF_FIRST = re.compile(r"상반기")
_HALF_SECOND = re.compile(r"하반기")
_QUARTER = re.compile(r"([1-4])\s*분기")
_MONTH_WORD = re.compile(r"(?<!\d)(1[0-2]|0?[1-9])\s*월")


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
    """`2025년 8월`·`2025-08-15`·`2024년`·`2025년 상반기`·`2024년 3분기` 같은 표현을 기간으로 바꾼다.

    여러 날짜가 있으면 가장 이른 날 ~ 가장 늦은 날. 마지막 표현이 월까지만이고 질문에 `N일`이 없으면 끝을 그 달 말일로 둔다.
    날짜 없이 연도가 하나만 있으면 그해 전체(상반기·하반기·N분기가 있으면 그 부분)다.
    """
    text = unicodedata.normalize("NFKC", question)
    matches = _DATE.findall(_QUARTER.sub(" ", text))  # "N분기"의 숫자를 월로 읽지 않게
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
            first, last = _year_part(text)
            return PeriodHint(date(year, first, 1), _month_end(date(year, last, 1)))
        return PeriodHint()
    start, end = min(parsed), max(parsed)
    if not matches[-1][2] and not _DAY_MARK.search(text):
        end = _month_end(end)
    return PeriodHint(start, end)


def _year_part(text: str) -> tuple[int, int]:
    """연도 안의 부분 기간(첫 달, 끝 달): 상반기·하반기·N분기. 없으면 1~12월."""
    if _HALF_FIRST.search(text):
        return 1, 6
    if _HALF_SECOND.search(text):
        return 7, 12
    quarter = _QUARTER.search(text)
    if quarter:
        number = int(quarter.group(1))
        return 3 * number - 2, 3 * number
    return 1, 12


def month_numbers(question: str) -> frozenset[int]:
    """질문에 나온 달 번호(연도 없이 쓴 달 포함, 예: "6월과 7월" → {6, 7}). 날짜(`N월 N일`)의 달도 센다."""
    text = unicodedata.normalize("NFKC", question)
    return frozenset(int(m.group(1)) for m in _MONTH_WORD.finditer(text))


def outside(start: date, end: date, lo: date, hi: date) -> bool:
    """기간이 지원 범위 [lo, hi]와 전혀 겹치지 않는지."""
    return end < lo or start > hi


def clamp(start: date, end: date, lo: date, hi: date) -> tuple[date, date]:
    """기간을 지원 범위 [lo, hi] 안으로 자른다(겹치는지는 `outside`로 먼저 본다)."""
    return max(start, lo), min(end, hi)
