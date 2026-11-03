import json
from pathlib import Path

import pytest

from watt_contracts import REPORT_BODY_VERSION, load_report_schema, report_body_errors

HANDOFF = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달/contract"
EXAMPLES = sorted((HANDOFF / "examples").glob("*.json"))


def _example(name: str) -> dict:
    return json.loads((HANDOFF / "examples" / name).read_text(encoding="utf-8"))


def test_copy_matches_handoff_schema():
    original = json.loads((HANDOFF / "report_body.schema.json").read_text(encoding="utf-8"))
    assert load_report_schema() == original


def test_schema_version_is_frozen():
    assert load_report_schema()["properties"]["schema_version"]["const"] == REPORT_BODY_VERSION


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_handoff_examples_pass(path):
    assert report_body_errors(json.loads(path.read_text(encoding="utf-8"))) == []


def test_unknown_field_and_external_alert_are_rejected():
    body = _example("weekly_fake.json")
    body["extra"] = 1
    body["basis"]["alerts"]["external_data"] = True
    errors = report_body_errors(body)
    assert any(e.startswith("(본문)") for e in errors)
    assert any(e.startswith("basis/alerts/external_data") for e in errors)
