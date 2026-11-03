"""SMP 현황 계산(`watt_data.db.smp_stats`) — 합성 일별 값으로 요약·월별·상하위·전년 비교 규칙을 확인한다."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from watt_data.db import smp_stats as st

D = date.fromisoformat


def days(start: str, *values) -> list[st.Day]:
    """start부터 하루씩. None은 값이 빈 날(목록에서 뺀다)."""
    first = D(start)
    return [st.Day(first + timedelta(n), Decimal(str(v))) for n, v in enumerate(values) if v is not None]


def test_summary_mean_is_simple_day_mean_and_counts_missing_days():
    got = st.summary(days("2025-03-01", 100, None, 130, 90), D("2025-03-01"), D("2025-03-05"))
    assert got["mean"] == 320 / 3  # 빈 날은 0으로 채우지 않는다
    assert (got["observed_days"], got["missing_days"]) == (3, 2)  # 03-02 빈 값, 03-05 행 없음
    assert got["high"] == {"value": 130.0, "date": "2025-03-03", "tie": False}
    assert got["low"] == {"value": 90.0, "date": "2025-03-04", "tie": False}


def test_summary_tie_takes_earliest_day():
    got = st.summary(days("2025-03-01", 120, 150, 150, 110, 110), D("2025-03-01"), D("2025-03-05"))
    assert got["high"] == {"value": 150.0, "date": "2025-03-02", "tie": True}
    assert got["low"] == {"value": 110.0, "date": "2025-03-04", "tie": True}


def test_summary_empty_is_none():
    assert st.summary([], D("2025-03-01"), D("2025-03-02")) is None


def test_ranked_top_and_bottom_order_ties_by_date():
    series = days("2025-03-01", 100, 140, 120, 140, 90, 95, 130)
    top = st.ranked(series, high=True)
    assert [(r["rank"], r["date"]) for r in top[:2]] == [(1, "2025-03-02"), (2, "2025-03-04")]
    assert len(top) == st.TOP_N
    assert [r["value"] for r in st.ranked(series, high=False)] == [90.0, 95.0, 100.0, 120.0, 130.0]


def test_monthly_uses_daily_values_and_change_only_between_whole_months():
    series = days("2025-01-01", *([100] * 31), *([130] * 28)) + days("2025-03-01", 140, 150) + days("2025-05-01", 80)
    got = st.monthly(series, D("2025-01-01"), D("2025-05-31"))
    assert [m["month"] for m in got] == ["2025-01", "2025-02", "2025-03", "2025-05"]
    jan, feb, mar, may = got
    assert (jan["mean"], jan["max"], jan["min"], jan["observed_days"]) == (100.0, 100.0, 100.0, 31)
    assert jan["change_pct"] is None  # 12월이 기간 밖
    assert feb["change_pct"] == pytest.approx(30.0)  # 1·2월 모두 기간 안에 한 달 전체
    assert mar["change_pct"] == pytest.approx((145 - 130) / 130 * 100)  # 빈 날이 있어도 달 전체가 기간 안이면 비교
    assert may["change_pct"] is None  # 4월이 목록에 없다


def test_monthly_partial_month_is_not_compared():
    series = days("2025-08-31", 90) + days("2025-09-01", *([120] * 30))
    got = st.monthly(series, D("2025-08-31"), D("2025-09-30"))  # 8월은 하루만 기간 안
    assert [(m["month"], m["observed_days"], m["change_pct"]) for m in got] == [
        ("2025-08", 1, None),
        ("2025-09", 30, None),
    ]
    cut = st.monthly(days("2025-02-01", *([110] * 28)) + days("2025-03-01", 120), D("2025-02-01"), D("2025-03-01"))
    assert cut[1]["change_pct"] is None  # 3월이 하루만 기간 안


def test_year_over_year_ok():
    cur, prev = days("2025-03-01", 110, 130), days("2024-03-01", 100, 100)
    got = st.year_over_year(cur, prev, D("2024-03-01"), D("2024-03-02"))
    assert (got["status"], got["mean"], got["change_pct"], got["observed_days"]) == ("ok", 100.0, 20.0, 2)


def test_year_over_year_incomplete_or_missing_is_no_data():
    cur = days("2025-03-01", 110, 130)
    partial = st.year_over_year(cur, days("2024-03-02", 100), D("2024-03-01"), D("2024-03-02"))
    assert (partial["status"], partial["reason"], partial["mean"]) == ("no_data", "prev_incomplete", None)
    assert partial["observed_days"] == 1
    assert st.year_over_year(cur, [], D("2024-03-01"), D("2024-03-02"))["reason"] == "no_prev"
    assert st.year_over_year([], days("2024-03-01", 1, 2), D("2024-03-01"), D("2024-03-02"))["reason"] == "no_current"


def test_hourly_keeps_settlement_hours():
    got = st.hourly([1, 24], [Decimal("90.5"), Decimal("120")], [3, 3])
    assert got == [{"hour": 1, "mean": 90.5, "days": 3}, {"hour": 24, "mean": 120.0, "days": 3}]
