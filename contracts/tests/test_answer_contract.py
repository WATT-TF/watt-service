import json
from importlib.resources import files

import pytest

from watt_contracts import CAVEAT_CODES, SOURCE_FILES, STATUSES, load_schema, schema_errors

EXAMPLES = files("watt_contracts") / "schemas" / "examples"


def test_code_tables_come_from_schema():
    assert STATUSES == ("answered", "partial", "refused")
    assert "OUT_OF_SCOPE" in CAVEAT_CODES
    assert all(name[:2] in {"00", "01", "02", "03", "04"} for name in SOURCE_FILES)
    assert load_schema()["additionalProperties"] is False


@pytest.mark.parametrize("name", ["answered", "partial", "refused"])
def test_provided_examples_pass_schema(name):
    example = json.loads((EXAMPLES / f"06_answer_example_{name}.json").read_text(encoding="utf-8"))
    assert schema_errors(example) == []
    assert example["status"] == name


def test_unknown_field_is_rejected():
    example = json.loads((EXAMPLES / "06_answer_example_answered.json").read_text(encoding="utf-8"))
    example["extra"] = 1
    assert schema_errors(example)


def test_caveat_codes_are_exactly_the_supplied_eight():
    # 06 is the Aimwith-supplied file, byte for byte. Codes outside it fail the evaluator's schema check.
    assert CAVEAT_CODES == (
        "UNIT_CORRECTED_2025H1",
        "NO_IRRADIANCE_BEFORE_2024_03",
        "NO_WEATHER_2026",
        "SHORT_HISTORY_FACILITY",
        "ESTIMATED_SETTLEMENT",
        "CAPACITY_FACTOR_SIMPLE",
        "ZERO_OR_MISSING_DAYS",
        "OUT_OF_SCOPE",
    )


def test_schema_is_v10_freeze_with_added_units():
    """06 v1.0 동결본(2026-10-29): 파일명은 그대로, 단위 m/s·할·cm와 선택 필드 detail_answer·doc_sources 추가."""
    from watt_contracts import SCHEMA_VERSION, UNITS, load_schema

    schema = load_schema()
    assert SCHEMA_VERSION == "v1.0" and schema["title"].endswith("v1.0")
    assert UNITS[-3:] == ("m/s", "할", "cm")
    assert {"detail_answer", "doc_sources"} <= set(schema["properties"])
    assert not {"detail_answer", "doc_sources"} & set(schema["required"])
