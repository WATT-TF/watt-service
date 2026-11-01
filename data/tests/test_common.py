"""query.common: ToolResult 형식·검사, 입력 오류 객체, 비교 함수 (합성 값)."""

from datetime import date

import pytest

from watt_data.query.common import (
    Evidence,
    Excluded,
    Members,
    ToolError,
    ToolResult,
    Usage,
    ValueRow,
    coverage_of,
    difference,
    ratio,
)

SOURCE = "01_보령태양광_발전량_일별.csv"


def _usage(**extra):
    return Usage(("BR-PV01",), date(2024, 1, 1), date(2024, 1, 31), ("발전량",), **extra)


def test_tool_result_to_dict_matches_schema_shape():
    row = ValueRow("2024-01", 12.345678, "kWh", "sum(발전량_kWh)", None, date(2024, 1, 1), date(2024, 1, 31), None, 31)
    result = ToolResult(
        "get_monthly_series",
        (row,),
        (Evidence(SOURCE, "설비ID in [BR-PV01] and 2024-01-01<=일자<=2024-01-31", ("설비ID", "일자"), 31),),
        _usage(),
        "full",
        Members(("BR-PV01",), (Excluded("BR-PV06", "no_data_in_period"),)),
        ("메모",),
    )
    out = result.to_dict()
    assert list(out) == [
        "tool",
        "values",
        "members",
        "evidence",
        "usage",
        "coverage",
        "notes",
        "diagnostics",
        "facilities",
        "refusal",
    ]
    assert out["facilities"] == [] and out["refusal"] is None
    assert out["diagnostics"] == [] and out["usage"]["raw_check"] is None
    assert out["values"][0] == {
        "label": "2024-01",
        "facility_id": None,
        "period_start": "2024-01-01",
        "period_end": "2024-01-31",
        "value": 12.345678,  # 반올림하지 않는다
        "unit": "kWh",
        "formula": "sum(발전량_kWh)",
        "rank": None,
        "observed_days": 31,
        "evidence": 0,  # 그 호출 evidence 줄 인덱스(답 조립이 source_ref로 다시 매김)
        "missing_facilities": [],  # 하루 행에서 행 자체가 없는 설비(요약 문장용, figures 아님)
    }
    assert out["members"] == {
        "included": ["BR-PV01"],
        "excluded": [{"facility_id": "BR-PV06", "reason": "no_data_in_period"}],
    }
    assert out["evidence"][0]["columns"] == ["설비ID", "일자"]
    assert out["usage"]["start"] == "2024-01-01" and out["usage"]["clipped"] is False


def test_unit_must_be_06_unit():
    with pytest.raises(ValueError):
        ValueRow("x", 1.0, "km/h", "f")  # 06 v1.0 단위 enum에 없음


def test_source_file_must_be_06_source():
    with pytest.raises(ValueError):
        Evidence("05_questions_public.jsonl", "f", (), 0)


EVIDENCE = (Evidence(SOURCE, "설비ID in [BR-PV01] and 2024-01-01<=일자<=2024-01-31", ("설비ID", "일자"), 31),)


def test_none_coverage_cannot_carry_values():
    row = ValueRow("x", 1.0, "kWh", "f")
    with pytest.raises(ValueError):
        ToolResult("t", (row,), EVIDENCE, _usage(), "none")
    empty = ValueRow("x", None, "kWh", "f")
    assert ToolResult("t", (empty,), EVIDENCE, _usage(), "none").coverage == "none"


@pytest.mark.parametrize("index", [-1, 1])
def test_value_row_must_point_at_an_existing_evidence_line(index):
    """값 행의 근거 줄 인덱스는 그 결과의 evidence 범위 안이어야 한다(답 조립이 source_ref로 옮긴다)."""
    with pytest.raises(ValueError):
        ToolResult("t", (ValueRow("x", 1.0, "kWh", "f", evidence=index),), EVIDENCE, _usage(), "full")
    with pytest.raises(ValueError):
        ToolResult("t", (ValueRow("x", 1.0, "kWh", "f"),), (), _usage(), "full")  # 근거 없는 값


def test_unknown_codes_rejected():
    with pytest.raises(ValueError):
        ToolError("guess", "x")
    with pytest.raises(ValueError):
        Excluded("BR-PV01", "broken")
    with pytest.raises(ValueError):
        ToolResult("t", (), (), _usage(), "most")


def test_tool_error_to_dict_omits_empty_fields():
    assert ToolError("unknown_tool", "없음").to_dict() == {"error": "unknown_tool", "message": "없음"}
    full = ToolError("unknown_facility", "x", "facility_ids", ("A", "B")).to_dict()
    assert full["field"] == "facility_ids" and full["valid"] == ["A", "B"]


def test_difference_and_ratio():
    assert difference(10.0, 15.0) == 5.0 and difference(15.0, 10.0) == 5.0  # |b − a| (DEC-20261030-01)
    assert ratio(10.0, 15.0) == 1.5  # b / a
    assert ratio(0.0, 5.0) is None  # 0으로 나누지 않는다
    assert difference(None, 1.0) is None and ratio(1.0, None) is None


def test_coverage_of():
    assert coverage_of(("full", "full")) == "full"
    assert coverage_of(("full", "partial")) == "partial"
    assert coverage_of(("full", "none")) == "partial"
    assert coverage_of(("none",)) == "none"
    assert coverage_of(()) == "none"


def test_diagnostics_are_separate_from_values():
    ratio = ValueRow("원본÷보정 배율", 1000.0, "배", "f")
    result = ToolResult(
        "t", (ValueRow("x", 1.0, "kWh", "f"),), EVIDENCE, _usage(raw_check="ok"), "full", diagnostics=(ratio,)
    )
    out = result.to_dict()
    assert [v["unit"] for v in out["values"]] == ["kWh"]  # figures 후보에 진단 값이 섞이지 않는다
    assert [v["unit"] for v in out["diagnostics"]] == ["배"] and out["usage"]["raw_check"] == "ok"
    with pytest.raises(ValueError):
        ToolResult("t", (), (), _usage(), "none", diagnostics=(ratio,))  # 값이 없으면 진단 값도 없다


def test_raw_check_codes():
    for code in ("ok", "not_applicable", "raw_missing", "zero_denominator"):
        assert _usage(raw_check=code).raw_check == code
    with pytest.raises(ValueError):
        _usage(raw_check="failed")


def test_excluded_days_reason_and_count():
    from watt_data.query.common import ExcludedDays

    usage = _usage(excluded_days=(ExcludedDays("smp_missing", 2),))
    assert usage.to_dict()["excluded_days"] == [{"reason": "smp_missing", "days": 2}]
    assert _usage().to_dict()["excluded_days"] == []
    with pytest.raises(ValueError):
        ExcludedDays("unknown", 1)
    with pytest.raises(ValueError):
        ExcludedDays("smp_missing", 0)  # 뺀 날이 없으면 만들지 않는다


def test_excluded_day_reasons_cover_all_tools():
    from watt_data.query.common import EXCLUDED_DAY_REASONS, ExcludedDays

    assert EXCLUDED_DAY_REASONS == (
        "smp_missing",
        "metric_missing",
        "no_row",
        "irradiance_missing",
        "irradiance_zero",
        "generation_missing",
        "capacity_missing",
        "condition_missing",
    )
    for reason in EXCLUDED_DAY_REASONS:
        assert ExcludedDays(reason, 1).reason == reason


@pytest.mark.parametrize("raw", ["NaN", "nan", "inf", "-inf", "", "  ", "abc"])
def test_number_treats_non_finite_and_blank_as_missing(raw):
    """NaN·무한대는 결측으로 다룬다(합계·최댓값을 망가뜨리지 않게). 0과 쉼표 숫자는 그대로."""
    from watt_data.query.csv_io import number

    assert number({"x": raw}, "x") is None
    assert number({"x": "0"}, "x") == 0.0 and number({"x": "1,234.5"}, "x") == 1234.5
