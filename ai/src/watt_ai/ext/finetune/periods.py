"""기간 표현: 질의 문구와 도구 인자(`YYYY-MM` 또는 `YYYY-MM-DD`)를 같은 규칙으로 만든다.

정답 인자 표기 규칙: 한 달 이상 온달 기간은 `YYYY-MM`, 일 단위가 들어가면 `YYYY-MM-DD`.
상대 표현(지난달·올해)은 기준일이 없어 만들지 않는다.
"""

from __future__ import annotations

import calendar
import random
from dataclasses import dataclass
from datetime import date, timedelta

# span 별로 허용하는 기간 종류
SPANS: dict[str, tuple[str, ...]] = {
    "any": ("month", "day", "month_range", "day_range", "quarter", "half", "year"),
    "multi": ("month", "month_range", "day_range", "quarter", "half", "year"),  # 2일 이상
    "months": ("month_range", "quarter", "half", "year"),  # 2개월 이상
    "day": ("day",),
}
_WEIGHTS = {"month": 35, "day": 15, "month_range": 20, "day_range": 10, "quarter": 10, "half": 5, "year": 5}


@dataclass(frozen=True)
class PeriodMention:
    text: str
    start: str
    end: str
    first: date
    last: date


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def _months(lo: date, hi: date) -> list[tuple[int, int]]:
    """[lo, hi] 안에 온달로 들어가는 (연, 월)."""
    result, year, month = [], lo.year, lo.month
    while date(year, month, 1) <= hi:
        if date(year, month, 1) >= lo and _month_end(year, month) <= hi:
            result.append((year, month))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return result


def _month_text(rng: random.Random, year: int, month: int) -> str:
    return rng.choice((f"{year}년 {month}월", f"{year % 100}년 {month}월", f"{year}-{month:02d}", f"{year}.{month}"))


def _day_text(rng: random.Random, d: date) -> str:
    return rng.choice(
        (
            f"{d.year}년 {d.month}월 {d.day}일",
            f"{d.isoformat()}",
            f"{d.year}.{d.month}.{d.day}",
            f"{d.year}/{d.month}/{d.day}",
        )
    )


def _span(months: list[tuple[int, int]], start: int, count: int) -> list[tuple[int, int]] | None:
    """months[start]부터 연속 count개월이면 그 목록."""
    chunk = months[start : start + count]
    if len(chunk) < count:
        return None
    for (y1, m1), (y2, m2) in zip(chunk, chunk[1:], strict=False):
        if (y2, m2) != ((y1 + 1, 1) if m1 == 12 else (y1, m1 + 1)):
            return None
    return chunk


def _mention(text: str, ym_first: tuple[int, int], ym_last: tuple[int, int]) -> PeriodMention:
    first, last = date(*ym_first, 1), _month_end(*ym_last)
    return PeriodMention(text, f"{ym_first[0]}-{ym_first[1]:02d}", f"{ym_last[0]}-{ym_last[1]:02d}", first, last)


def _day_mention(text: str, first: date, last: date) -> PeriodMention:
    return PeriodMention(text, first.isoformat(), last.isoformat(), first, last)


def _make(kind: str, rng: random.Random, lo: date, hi: date) -> PeriodMention | None:
    months = _months(lo, hi)
    if not months:
        return None
    if kind == "month":
        y, m = rng.choice(months)
        text = rng.choice((_month_text(rng, y, m), f"{y}년 {m}월 한 달"))
        return _mention(text, (y, m), (y, m))
    if kind == "day":
        y, m = rng.choice(months)
        d = date(y, m, rng.randint(1, _month_end(y, m).day))
        return _day_mention(_day_text(rng, d), d, d)
    if kind == "month_range":
        count = rng.randint(2, 6)
        chunk = _span(months, rng.randrange(len(months)), count)
        if not chunk:
            return None
        (y1, m1), (y2, m2) = chunk[0], chunk[-1]
        if y1 == y2:
            text = rng.choice((f"{y1}년 {m1}월부터 {m2}월까지", f"{y1}년 {m1}~{m2}월", f"{y1}.{m1}~{y2}.{m2}"))
        else:
            text = rng.choice((f"{y1}년 {m1}월부터 {y2}년 {m2}월까지", f"{y1}.{m1}~{y2}.{m2}"))
        return _mention(text, chunk[0], chunk[-1])
    if kind == "day_range":
        y, m = rng.choice(months)
        last_day = _month_end(y, m).day
        d1 = rng.randint(1, last_day - 2)
        d2 = rng.randint(d1 + 1, min(last_day, d1 + 14))
        first, last = date(y, m, d1), date(y, m, d2)
        text = rng.choice(
            (
                f"{y}년 {m}월 {d1}일부터 {d2}일까지",
                f"{first.isoformat()}~{last.isoformat()}",
                f"{y}년 {m}월 {d1}~{d2}일",
            )
        )
        return _day_mention(text, first, last)
    if kind == "quarter":
        quarters = [(y, q) for y, m in months if (m - 1) % 3 == 0 for q in [(m - 1) // 3 + 1] if (y, m + 2) in months]
        if not quarters:
            return None
        y, q = rng.choice(quarters)
        return _mention(rng.choice((f"{y}년 {q}분기", f"{y % 100}년 {q}분기")), (y, 3 * q - 2), (y, 3 * q))
    if kind == "half":
        halves = [(y, m) for y, m in months if m in (1, 7) and (y, m + 5) in months]
        if not halves:
            return None
        y, m = rng.choice(halves)
        label = "상반기" if m == 1 else "하반기"
        return _mention(f"{y}년 {label}", (y, m), (y, m + 5))
    if kind == "year":
        years = [y for y, m in months if m == 1 and (y, 12) in months]
        if not years:
            return None
        y = rng.choice(years)
        return _mention(rng.choice((f"{y}년", f"{y}년 한 해", f"{y}년 전체")), (y, 1), (y, 12))
    raise ValueError(kind)


def sample_period(rng: random.Random, lo: date, hi: date, span: str = "any") -> PeriodMention:
    """[lo, hi] 안의 기간 하나. 고른 종류가 불가능하면 다른 종류로 다시 고른다."""
    kinds = list(SPANS[span])
    while kinds:
        kind = rng.choices(kinds, weights=[_WEIGHTS[k] for k in kinds])[0]
        mention = _make(kind, rng, lo, hi)
        if mention is not None:
            return mention
        kinds.remove(kind)
    raise ValueError(f"{lo}~{hi} 안에서 {span} 기간을 만들 수 없다")


def sample_outside(rng: random.Random, supported: tuple[date, date], years: int = 2) -> PeriodMention:
    """제공 기간과 하루도 겹치지 않는 기간(앞 또는 뒤로 최대 years년)."""
    lo, hi = supported
    before = (date(lo.year - years, 1, 1), lo - timedelta(days=1))
    after = (hi + timedelta(days=1), date(hi.year + years, 12, 31))
    window = rng.choice((before, after))
    return sample_period(rng, *window, span=rng.choice(("any", "any", "months")))


def sample_future(rng: random.Random, supported: tuple[date, date], years: int = 1) -> PeriodMention:
    hi = supported[1]
    return sample_period(rng, hi + timedelta(days=1), date(hi.year + years, 12, 31))


def _shift(year: int, month: int, delta: int) -> tuple[int, int]:
    index = year * 12 + month - 1 + delta
    return index // 12, index % 12 + 1


def sample_straddle(rng: random.Random, supported: tuple[date, date]) -> PeriodMention:
    """제공 기간의 시작 또는 끝을 가로질러 일부만 겹치는 기간(온달 단위)."""
    lo, hi = supported
    if rng.random() < 0.5:
        edge, before, after = (lo.year, lo.month), rng.randint(1, 4), rng.randint(0, 4)
        if lo.day != 1:
            after = max(after, 1)
    else:
        edge, before, after = (hi.year, hi.month), rng.randint(0, 4), rng.randint(1, 4)
        if hi != _month_end(hi.year, hi.month):
            before = max(before, 1)
    (y1, m1), (y2, m2) = _shift(*edge, -before), _shift(*edge, after)
    text = f"{y1}년 {m1}월부터 {m2}월까지" if y1 == y2 else f"{y1}년 {m1}월부터 {y2}년 {m2}월까지"
    return _mention(text, (y1, m1), (y2, m2))
