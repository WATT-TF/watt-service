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
