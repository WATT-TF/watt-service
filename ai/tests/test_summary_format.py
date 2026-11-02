"""요약 표시 형식(`core.summary_format`): 단위별 자릿수·쉼표·기간 표기."""

from __future__ import annotations

from datetime import date

import pytest

from watt_ai.core.summary_format import korean_period, quantity


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (12345.678, "kWh", "12,345.7 kWh"),
        (98765.5, "원", "98,766원"),
        (12.34, "%", "12.3%"),
        (0.22349, "kWh/kW/MJ", "0.223 kWh/kW/MJ"),
        (0.26, "kWh/MJ", "0.3 kWh/MJ"),
        (17.0, "일", "17일"),
        (-0.01, "kWh", "0.0 kWh"),
    ],
)
def test_quantity_rounds_by_unit_table(value, unit, expected):
    assert quantity(value, unit) == expected


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (date(2024, 2, 3), date(2024, 2, 3), "2024년 2월 3일"),
        (date(2024, 2, 1), date(2024, 2, 29), "2024년 2월"),
        (date(2024, 2, 1), date(2024, 2, 28), "2024년 2월 1일~2024년 2월 28일"),
        (date(2024, 1, 1), date(2024, 2, 29), "2024년 1월 1일~2024년 2월 29일"),
    ],
)
def test_korean_period(start, end, expected):
    assert korean_period(start, end) == expected
