"""기간 헬퍼 분리 확인: `hints`로 가져와도 같은 함수이고, 합성 표현을 읽는다."""

from __future__ import annotations

from datetime import date

from watt_ai.core import hints, hints_period


def test_hints_reexports_period_helpers():
    assert hints.parse_period is hints_period.parse_period and hints.month_numbers is hints_period.month_numbers


def test_half_year_and_month_numbers():
    assert hints_period.parse_period("2025년 상반기").end == date(2025, 6, 30)
    assert hints_period.month_numbers("6월과 7월") == frozenset({6, 7})
