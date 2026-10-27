"""2025H1 unit-correction contract for generation calculations.

The supplied 01 CSV already stores corrected kWh in 발전량_kWh for flagged rows and keeps the
raw value (x1000) in 발전량_원본_kWh. Calculations must not divide those rows again, whatever
the column order. Expectations are written by hand for synthetic rows, and for the supplied
CSV they are recomputed here with csv + Decimal from explicitly named columns only.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pytest

from watt_data.paths import find_data_dir
from watt_data.query.calculations import (
    daily_generation,
    daily_generation_average,
    estimated_settlement,
    generation_sum,
    monthly_generation,
    rank_facilities,
)

pytestmark = pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")

DATA = find_data_dir() or Path(".")
GEN_CSV = next(DATA.glob("01_*.csv"), DATA / "01_missing.csv")
SMP_CSV = next(DATA.glob("03_*.csv"), DATA / "03_missing.csv")
CSV_ORDER = (
    "설비ID",
    "발전설비명_원본",
    "발전본부",
    "설치유형_추정",
    "일자",
    "설비용량_kW",
    "발전량_kWh",
    "이용률",
    "단위보정",
    "발전량_원본_kWh",
    "발전량_이상플래그",
)


def _row(day: str, kwh: str, raw: str | None, flag: str, order=CSV_ORDER, facility="BR-PV01") -> dict:
    values = {
        "설비ID": facility,
        "발전설비명_원본": "plant name",
        "발전본부": "hq",
        "설치유형_추정": "ground",
        "일자": day,
        "설비용량_kW": "100",
        "발전량_kWh": kwh,
        "이용률": "0.1",
        "단위보정": flag,
        "발전량_원본_kWh": raw,
        "발전량_이상플래그": "",
    }
    return {key: values[key] for key in order if not (key == "발전량_원본_kWh" and raw is None)}


def test_corrected_row_with_raw_value_is_not_divided_again_in_csv_order():
    rows = [_row("2025-03-01", "224.256", "224256", "Y(÷1000)")]
    assert generation_sum(rows, "2025-03-01", "2025-03-01").value == pytest.approx(224.256)


def test_column_order_does_not_change_the_result():
    reordered = tuple(reversed(CSV_ORDER))
    raw_first = ("발전량_원본_kWh", "단위보정", "발전량_kWh", "일자", "설비ID", "발전설비명_원본")
    for order in (CSV_ORDER, reordered, raw_first):
        rows = [
            _row("2025-03-01", "224.256", "224256", "Y(÷1000)", order=order),
            _row("2025-03-02", "10", "10", "N", order=order),
        ]
        assert generation_sum(rows, "2025-03-01", "2025-03-02").value == pytest.approx(234.256), order


def test_flagged_row_whose_raw_equals_value_is_still_uncorrected_and_divided():
    rows = [_row("2025-03-01", "224256", "224256", "Y(÷1000)")]
    assert generation_sum(rows, "2025-03-01", "2025-03-01").value == pytest.approx(224.256)


def test_flagged_row_without_raw_column_keeps_dictionary_correction():
    # Existing fixture contract: without a raw-value column a flagged value is taken as Wh.
    rows = [_row("2025-03-01", "224256", None, "Y(÷1000)")]
    assert "발전량_원본_kWh" not in rows[0]
    assert generation_sum(rows, "2025-03-01", "2025-03-01").value == pytest.approx(224.256)


def test_unflagged_zero_and_missing_values():
    rows = [_row("2024-07-01", "10", "10", "N"), _row("2024-07-02", "0", "0", "N"), _row("2024-07-03", "", "", "N")]
    result = generation_sum(rows, "2024-07-01", "2024-07-03")
    assert result.value == pytest.approx(10.0)
    assert "UNOBSERVED_GENERATION" in result.data_caveats
    assert "ZERO_OR_MISSING_DAYS" in result.data_caveats


def test_mixed_period_across_both_correction_boundaries():
    rows = [
        _row("2024-12-31", "5", "5", "N"),
        _row("2025-01-01", "1.5", "1500", "Y(÷1000)"),
        _row("2025-06-30", "2.25", "2250", "Y(÷1000)"),
        _row("2025-07-01", "7", "7", "N"),
    ]
    assert generation_sum(rows, "2024-12-31", "2025-07-01").value == pytest.approx(15.75)
    assert daily_generation(rows, "2024-12-31", "2025-07-01").value == {
        "2024-12-31": 5.0,
        "2025-01-01": 1.5,
        "2025-06-30": 2.25,
        "2025-07-01": 7.0,
    }


@pytest.mark.parametrize("raw", ["", "999"])
def test_ambiguous_flagged_row_is_rejected_not_guessed(raw):
    rows = [_row("2025-03-01", "224.256", raw, "Y(÷1000)")]
    with pytest.raises(ValueError, match="단위보정"):
        generation_sum(rows, "2025-03-01", "2025-03-01")


# ---- supplied CSV, recomputed independently from explicit columns ----


def _supplied():
    with open(GEN_CSV, encoding="utf-8-sig", newline="") as handle:
        gen = list(csv.DictReader(handle))
    with open(SMP_CSV, encoding="utf-8-sig", newline="") as handle:
        smp = {row["일자"]: Decimal(row["SMP_주간평균_07to18"]) for row in csv.DictReader(handle)}
    return gen, smp


def _expected_daily(gen, start, end, facilities=None):
    totals = defaultdict(Decimal)
    for row in gen:
        if (
            start <= row["일자"] <= end
            and (facilities is None or row["설비ID"] in facilities)
            and row["발전량_kWh"] != ""
        ):
            totals[row["일자"]] += Decimal(row["발전량_kWh"])
    return dict(totals)


def _close(actual, expected: Decimal) -> bool:
    return abs(Decimal(repr(actual)) - expected) <= Decimal("1e-9") * max(Decimal(1), abs(expected))


WINDOWS = [
    ("2024-07-01", "2024-07-31"),  # outside the correction period
    ("2024-12-30", "2025-01-02"),  # crosses the start
    ("2025-03-01", "2025-03-31"),  # inside
    ("2025-06-29", "2025-07-02"),  # crosses the end
]


@pytest.mark.parametrize("start,end", WINDOWS)
@pytest.mark.parametrize("facilities", [["BR-PV01"], ["SB-PV01", "BR-PV03"], None])
def test_supplied_csv_sum_daily_average_and_monthly_match_explicit_columns(start, end, facilities):
    gen, _ = _supplied()
    daily = _expected_daily(gen, start, end, facilities)
    total = sum(daily.values(), Decimal(0))
    assert _close(generation_sum(GEN_CSV, start, end, facilities).value, total)
    computed_daily = daily_generation(GEN_CSV, start, end, facilities).value
    assert set(computed_daily) == set(daily)
    assert all(_close(computed_daily[d], daily[d]) for d in daily)
    assert _close(daily_generation_average(GEN_CSV, start, end, facilities).value, total / len(daily))
    months = defaultdict(Decimal)
    for d, v in daily.items():
        months[d[:7]] += v
    computed_months = monthly_generation(GEN_CSV, start, end, facilities).value
    assert set(computed_months) == set(months)
    assert all(_close(computed_months[m], months[m]) for m in months)


@pytest.mark.parametrize("start,end", WINDOWS)
def test_supplied_csv_facility_totals_and_settlement_match_explicit_columns(start, end):
    gen, smp = _supplied()
    per_facility = defaultdict(Decimal)
    settlement = Decimal(0)
    for row in gen:
        if start <= row["일자"] <= end and row["설비ID"] == "BR-PV01" and row["발전량_kWh"] != "":
            settlement += Decimal(row["발전량_kWh"]) * smp[row["일자"]]
        if start <= row["일자"] <= end and row["발전량_kWh"] != "":
            per_facility[row["설비ID"]] += Decimal(row["발전량_kWh"])
    ranked = dict(rank_facilities(GEN_CSV, start, end).value)
    assert set(ranked) == set(per_facility)
    assert all(_close(ranked[f], per_facility[f]) for f in per_facility)
    assert _close(estimated_settlement(GEN_CSV, SMP_CSV, start, end, ["BR-PV01"]).value, settlement)
