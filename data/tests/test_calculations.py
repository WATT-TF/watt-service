import pytest

from watt_contracts import CAVEAT_CODES
from watt_data.paths import find_data_dir
from watt_data.paths import provided_files as _data_files
from watt_data.query.calculations import (
    average_utilization,
    estimated_settlement,
    generation_sum,
    monthly_generation,
    rank_facilities,
    weekly_smp_average,
)

pytestmark = pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")


def generation_rows():
    return [
        {"facility_id": "A", "date": "2025-01-01", "generation_kwh": "10", "utilization": "0.1"},
        {"facility_id": "B", "date": "2025-01-01", "generation_kwh": "30", "utilization": "0.3"},
        {"facility_id": "A", "date": "2025-01-02", "generation_kwh": "20", "utilization": "0"},
    ]


def test_sum_month_and_simple_average_use_inclusive_dates():
    rows = generation_rows()
    assert generation_sum(rows, "2025-01-01", "2025-01-01").value == 40
    assert monthly_generation(rows).value == {"2025-01": 60}
    result = average_utilization(rows)
    assert result.value == 0.13333333333333333
    assert "CAPACITY_FACTOR_SIMPLE" in result.data_caveats
    assert "ZERO_OR_MISSING_DAYS" in result.data_caveats


def test_ranking_and_input_mutation_change_result():
    rows = generation_rows()
    assert rank_facilities(rows).value == [("A", 30.0), ("B", 30.0)]
    rows[0]["generation_kwh"] = "100"
    assert rank_facilities(rows).value[0] == ("A", 120.0)


def test_weekly_smp_and_estimated_settlement_are_daily_products():
    smp = [{"date": "2025-01-01", "SMP_weekday_07to18": "100"}, {"date": "2025-01-02", "SMP_weekday_07to18": "200"}]
    assert list(weekly_smp_average(smp).value.values()) == [150.0]
    result = estimated_settlement(generation_rows(), smp)
    assert result.value == 8000.0
    assert "ESTIMATED_SETTLEMENT" in result.data_caveats


def test_generation_distinguishes_blank_null_zero_and_missing_requested_days():
    rows = [
        {"facility_id": "A", "date": "2025-01-01", "generation_kwh": ""},
        {"facility_id": "A", "date": "2025-01-02", "generation_kwh": None},
        {"facility_id": "A", "date": "2025-01-03", "generation_kwh": "0"},
    ]
    result = generation_sum(rows, "2025-01-01", "2025-01-04")
    assert result.value == 0
    assert result.status == "answered"
    # Blank, null and row-less days are all ZERO_OR_MISSING_DAYS (official 06 code), listed once.
    assert result.data_caveats.count("ZERO_OR_MISSING_DAYS") == 1
    assert set(result.data_caveats) <= set(CAVEAT_CODES)


def test_generation_with_only_unobserved_values_is_partial_not_zero():
    result = generation_sum(
        [
            {"facility_id": "A", "date": "2025-01-01", "generation_kwh": ""},
        ],
        "2025-01-01",
        "2025-01-01",
    )
    assert result.value is None
    assert result.status == "partial"
    assert result.data_caveats == ["ZERO_OR_MISSING_DAYS"]


def test_batch_data_root_requires_one_csv_per_public_prefix(tmp_path):
    for prefix in range(5):
        (tmp_path / f"{prefix:02d}_input.csv").write_text("x\n", encoding="utf-8")
    assert set(_data_files(tmp_path)) == {"00", "01", "02", "03", "04"}
    (tmp_path / "00_duplicate.csv").write_text("x\n", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="00: "):
        _data_files(tmp_path)


def _gen_rows(facility, *days):
    return [{"facility_id": facility, "date": d, "generation_kwh": "10"} for d in days]


def test_requested_range_without_rows_is_partial_missing_days_not_zero():
    result = generation_sum(_gen_rows("SB-PV01", "2024-12-11", "2024-12-18"), "2024-12-12", "2024-12-17", ["SB-PV01"])
    assert (result.value, result.figures, result.status) == (None, [], "partial")
    assert result.data_caveats == ["ZERO_OR_MISSING_DAYS"]


def test_range_before_short_history_data_is_short_history_not_missing_days():
    rows = _gen_rows("BR-PV06", "2026-04-01", "2026-04-02")
    empty = generation_sum(rows, "2026-03-01", "2026-03-31", ["BR-PV06"])
    assert (empty.status, empty.data_caveats) == ("partial", ["SHORT_HISTORY_FACILITY"])
    overlap = generation_sum(rows, "2026-03-30", "2026-04-02", ["BR-PV06"])
    assert overlap.value == 20.0
    assert "SHORT_HISTORY_FACILITY" in overlap.data_caveats
    assert "ZERO_OR_MISSING_DAYS" not in overlap.data_caveats


def test_mixed_facilities_without_rows_get_both_official_codes():
    rows = _gen_rows("BR-PV06", "2026-04-01") + _gen_rows("SB-PV01", "2024-12-11")
    result = generation_sum(rows, "2024-12-12", "2024-12-17", ["BR-PV06", "SB-PV01"])
    assert result.data_caveats == ["SHORT_HISTORY_FACILITY", "ZERO_OR_MISSING_DAYS"]


def test_generation_caveats_stay_inside_the_official_schema():
    rows = [
        {"facility_id": "A", "date": "2025-01-01", "generation_kwh": ""},
        {"facility_id": "A", "date": "2025-01-03", "generation_kwh": "0"},
    ]
    smp = [{"date": "2025-01-01", "SMP_weekday_07to18": "100"}, {"date": "2025-01-03", "SMP_weekday_07to18": "100"}]
    for result in (
        generation_sum(rows, "2025-01-01", "2025-01-04"),
        estimated_settlement(rows, smp, "2025-01-01", "2025-01-04"),
        generation_sum(rows, "2025-02-01", "2025-02-02", ["A"]),
    ):
        assert set(result.data_caveats) <= set(CAVEAT_CODES)
        assert len(result.data_caveats) == len(set(result.data_caveats))
