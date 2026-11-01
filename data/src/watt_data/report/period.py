"""보고서 기간과 비교 기간 — 기간 양끝 포함(README 59행).

- 주간은 월요일 시작 7일, 월간은 1일 시작 달력 월(BE 전달 자료 2-2절). 끝나지 않은 기간은 만들지 않는다.
- 데이터 기간은 제공 README 4행의 2023-11-01~2026-08-31(`query.selection`의 공통 지원 범위와 같은 값)이다.
  리플레이에서는 공개 상한(`data_until`)이 더 이르다. 어느 쪽을 넘어도 422다.
- 비교 기간이 데이터 기간 밖에 걸치면 비교하지 않고 사유를 남긴다(0으로 채워 증감률을 만들지 않는다, v2 2-4).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from ..query.selection import SUPPORTED_END, SUPPORTED_START
from .errors import ReportRequestError

DATA_START, DATA_END = SUPPORTED_START, SUPPORTED_END


@dataclass(frozen=True)
class Window:
    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def dates(self) -> tuple[date, ...]:
        return tuple(self.start + timedelta(days=i) for i in range(self.days))

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end

    def shift(self, days: int) -> Window:
        return Window(self.start + timedelta(days=days), self.end + timedelta(days=days))


@dataclass(frozen=True)
class Comparison:
    key: str  # 계약 comparison_key
    label: str
    window: Window
    available: bool
    reason: str | None


def weekly_window(period_start: date) -> Window:
    if period_start.weekday() != 0:
        raise ReportRequestError("period_invalid", f"주간 보고서는 월요일에 시작합니다: {period_start.isoformat()}")
    return Window(period_start, period_start + timedelta(days=6))


def check_reportable(window: Window, data_until: date) -> None:
    """데이터 기간 밖이면 out_of_range, 공개 상한에 걸쳐 끝나지 않았으면 period_incomplete."""
    if window.start < DATA_START or window.end > DATA_END:
        raise ReportRequestError(
            "out_of_range",
            f"{window.start.isoformat()}~{window.end.isoformat()}가 데이터 기간"
            f"({DATA_START.isoformat()}~{DATA_END.isoformat()})을 벗어납니다",
        )
    if window.end > data_until:
        code = "period_incomplete" if window.start <= data_until else "out_of_range"
        raise ReportRequestError(
            code, f"공개 상한 {data_until.isoformat()} 뒤 날짜가 있습니다: {window.end.isoformat()}"
        )


def _particle(word: str) -> str:
    """주격 조사(받침이 있으면 이, 없으면 가)."""
    code = ord(word[-1]) - 0xAC00
    return "이" if 0 <= code < 11172 and code % 28 else "가"


def _outside_reason(name: str, window: Window, verb: str) -> str | None:
    if window.start >= DATA_START:
        return None
    if window.end < DATA_START:
        return f"{name}{_particle(name)} 제공 데이터 기간({DATA_START.isoformat()}~) 밖이라 {verb}"
    last_outside = DATA_START - timedelta(days=1)
    return (
        f"{name} 일부({window.start.isoformat()}~{last_outside.strftime('%m-%d')})가 "
        f"제공 데이터 기간({DATA_START.isoformat()}~) 밖이라 {verb}"
    )


def prev_week(window: Window) -> Comparison:
    """전주 = 직전 월~일(v2 2-4)."""
    prev = window.shift(-7)
    reason = _outside_reason("전주", prev, "전주와 비교하지 않았습니다")
    return Comparison("prev_week", "전주", prev, reason is None, reason)


SAME_WEEKDAY_OUTSIDE = "비교 날짜가 제공 데이터 기간 밖"


def same_weekday_before(day: date) -> date | None:
    """일별 표의 전주 같은 요일. 데이터 기간 밖이면 None."""
    before = day - timedelta(days=7)
    return before if before >= DATA_START else None


# ---------- 월간 ----------
def month_window(year: int, month: int) -> Window:
    start = date(year, month, 1)
    following = date(year + month // 12, month % 12 + 1, 1)
    return Window(start, following - timedelta(days=1))


def add_months(window: Window, months: int) -> Window:
    """`window`가 시작하는 달에서 `months`만큼 옮긴 달력 월."""
    index = window.start.year * 12 + window.start.month - 1 + months
    return month_window(index // 12, index % 12 + 1)


def monthly_window(period_start: date) -> Window:
    if period_start.day != 1:
        raise ReportRequestError("period_invalid", f"월간 보고서는 1일에 시작합니다: {period_start.isoformat()}")
    return month_window(period_start.year, period_start.month)


def _compare(key: str, label: str, window: Window, verb: str) -> Comparison:
    reason = _outside_reason(label, window, verb)
    return Comparison(key, label, window, reason is None, reason)


def monthly_comparisons(window: Window) -> dict[str, Comparison]:
    """전월·전년 동월·연 누계·전년 동일 누계(v2 2-4). 데이터 기간 밖에 걸치면 비교하지 않는다."""
    prev_year_month = add_months(window, -12)
    return {
        "prev_month": _compare("prev_month", "전월", add_months(window, -1), "비교하지 않았습니다"),
        "prev_year_month": _compare("prev_year_month", "전년 동월", prev_year_month, "비교하지 않았습니다"),
        "ytd": _compare("ytd", "연 누계", Window(date(window.start.year, 1, 1), window.end), "내지 않았습니다"),
        "prev_year_ytd": _compare(
            "prev_year_ytd",
            "전년 동일 누계",
            Window(date(window.start.year - 1, 1, 1), prev_year_month.end),
            "비교하지 않았습니다",
        ),
    }


TREND_MONTHS = 13
TREND_OUTSIDE = "제공 데이터 기간(2023-11-01~) 밖"


def trend_months(window: Window) -> list[Window]:
    """보고서 달까지 최근 13개월(오래된 달부터)."""
    return [add_months(window, -k) for k in range(TREND_MONTHS - 1, -1, -1)]
