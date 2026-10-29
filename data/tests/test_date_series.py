"""query/date_series.py: 날짜당 값 읽기·집계·coverage (합성 입력)."""

from __future__ import annotations

from datetime import date

import pytest

from watt_data.query.date_series import aggregate, read_series, series_coverage
from watt_data.query.selection import Period


def _window(first, last):
    return Period(date.fromisoformat(first), date.fromisoformat(last))


def _rows(*pairs):
    return [{"일자": day, "값": value} for day, value in pairs]


def test_read_series_counts_values_blank_and_absent_days():
    rows = _rows(("2024-01-01", "1"), ("2024-01-02", ""), ("2024-01-04", "4"), ("2024-02-01", "99"))
    series = read_series(rows, "값", _window("2024-01-01", "2024-01-05"))
    assert dict(series.values) == {"2024-01-01": 1.0, "2024-01-04": 4.0}
    assert (series.rows_read, series.metric_missing, series.no_row) == (3, 1, 2)  # 1/3·1/5 행 없음


def test_read_series_tells_blank_days_from_days_without_a_row():
    rows = _rows(("2024-01-01", "1"), ("2024-01-02", ""), ("2024-01-04", "4"))
    series = read_series(rows, "값", _window("2024-01-01", "2024-01-05"))
    assert series.days_with_row == {"2024-01-01", "2024-01-02", "2024-01-04"}  # 빈 값 날은 행이 있다
    assert read_series(rows, "값", None).days_with_row == frozenset()


def test_read_series_ignores_nan_text_and_dedups_dates():
    rows = _rows(("2024-01-01", "nan"), ("2024-01-02", "2"), ("2024-01-02", "2"))
    series = read_series(rows, "값", _window("2024-01-01", "2024-01-02"))
    assert dict(series.values) == {"2024-01-02": 2.0}
    assert (series.rows_read, series.metric_missing, series.no_row) == (3, 1, 0)


def test_read_series_without_window_is_empty():
    series = read_series(_rows(("2024-01-01", "1")), "값", None)
    assert (dict(series.values), series.rows_read, series.no_row) == ({}, 0, 0)


@pytest.mark.parametrize(
    ("how", "value", "day", "tie"),
    [
        ("sum", 6.0, None, False),
        ("mean", 2.0, None, False),
        ("max", 3.0, "2024-01-03", False),
        ("min", 1.0, "2024-01-01", False),
    ],
)
def test_aggregate(how, value, day, tie):
    result = aggregate({"2024-01-01": 1.0, "2024-01-02": 2.0, "2024-01-03": 3.0}, how)
    assert (result.value, result.day, result.tie) == (value, day, tie)


def test_aggregate_ties_use_earliest_day_and_unknown_how_fails():
    values = {"2024-01-01": 5.0, "2024-01-02": 9.0, "2024-01-03": 9.0}
    assert (aggregate(values, "max").day, aggregate(values, "max").tie) == ("2024-01-02", True)
    with pytest.raises(ValueError):
        aggregate(values, "median")


def test_series_coverage():
    full = read_series(_rows(("2024-01-01", "1")), "값", _window("2024-01-01", "2024-01-01"))
    assert series_coverage(full, False) == "full" and series_coverage(full, True) == "partial"
    gap = read_series(_rows(("2024-01-01", "1")), "값", _window("2024-01-01", "2024-01-02"))
    assert series_coverage(gap, False) == "partial"
    assert series_coverage(read_series([], "값", _window("2024-01-01", "2024-01-02")), False) == "none"
