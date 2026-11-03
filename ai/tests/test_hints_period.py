"""기간 헬퍼 분리 확인: `hints`로 가져와도 같은 함수이고, 합성 표현을 읽는다."""

from __future__ import annotations

from datetime import date

import pytest

from watt_ai.core import hints, hints_period


def test_hints_reexports_period_helpers():
    assert hints.parse_period is hints_period.parse_period and hints.month_numbers is hints_period.month_numbers


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("2023년 11월부터 12월까지", date(2023, 11, 1), date(2023, 12, 31)),
        ("2024년 7~8월", date(2024, 7, 1), date(2024, 8, 31)),
        ("2025년 10월 1일부터 15일까지", date(2025, 10, 1), date(2025, 10, 15)),
        ("2025년 10월 1일에서 10월 9일", date(2025, 10, 1), date(2025, 10, 9)),
        ("25년 4분기", date(2025, 10, 1), date(2025, 12, 31)),
        ("24년 3월", date(2024, 3, 1), date(2024, 3, 31)),
        # 날짜에 붙지 않은 "N일"(개수)은 월말 늘이기를 막지 않는다
        ("2024년 2월 하위 3일", date(2024, 2, 1), date(2024, 2, 29)),
        ("2025.9~2026.1", date(2025, 9, 1), date(2026, 1, 31)),
    ],
)
def test_ranges_short_years_and_count_days(text, start, end):
    assert hints_period.parse_period(text) == hints_period.PeriodHint(start, end)


def test_non_date_numbers_are_not_years():
    assert hints_period.parse_period("최근 10년 추세") == hints_period.PeriodHint()


def test_half_year_and_month_numbers():
    assert hints_period.parse_period("2025년 상반기").end == date(2025, 6, 30)
    assert hints_period.month_numbers("6월과 7월") == frozenset({6, 7})
