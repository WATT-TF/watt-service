import pytest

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
    assert "UNOBSERVED_GENERATION" in result.data_caveats
    assert "MISSING_REQUESTED_DATES" in result.data_caveats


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
    assert "UNOBSERVED_GENERATION" in result.data_caveats


def test_batch_data_root_requires_one_csv_per_public_prefix(tmp_path):
    for prefix in range(5):
        (tmp_path / f"{prefix:02d}_input.csv").write_text("x\n", encoding="utf-8")
    assert set(_data_files(tmp_path)) == {"00", "01", "02", "03", "04"}
    (tmp_path / "00_duplicate.csv").write_text("x\n", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="00: "):
        _data_files(tmp_path)
