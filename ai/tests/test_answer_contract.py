from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

from watt_ai.core.answers import build_answer, explain_answer, validate_answer
from watt_contracts import schema_path
from watt_data.paths import find_data_dir
from watt_data.query.calculations import CalculationResult

pytestmark = pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")


ROOT = Path(__file__).resolve().parents[2]
DATA = "01_보령태양광_발전량_일별.csv"


def result(status="answered", *, figures=None, evidence=None, caveats=None):
    return CalculationResult(
        12.5,
        figures
        if figures is not None
        else [
            {
                "name": "generation",
                "value": 12.5,
                "unit": "kWh",
                "facility_id": "BR-PV01",
                "period_start": "2025-09-01",
                "period_end": "2025-09-01",
                "formula": "sum(generation_kwh)",
                "source_ref": 0,
            }
        ],
        evidence
        if evidence is not None
        else [
            {
                "source_file": DATA,
                "filter": "facility_id == 'BR-PV01' and date == '2025-09-01'",
                "columns": ["date", "generation_kwh"],
                "row_count": 1,
            }
        ],
        caveats or [],
        status,
    )


def test_answered_partial_and_refused_pass_source_schema():
    refused = CalculationResult(0, [], [], ["OUT_OF_SCOPE"], "refused")
    for calculation in (result(), result(status="partial"), refused):
        answer = build_answer("runtime-id", "runtime question", calculation)
        schema = json.loads(schema_path().read_text(encoding="utf-8"))
        assert not list(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(answer))
        assert answer["validation"]["schema_ok"] is True


def test_numeric_summary_and_source_refs_are_independently_traceable():
    answer = build_answer("runtime-id", "runtime question", result())
    assert validate_answer(answer) == answer["validation"]

    broken = copy.deepcopy(answer)
    broken["answer_summary"] = "계산 결과: 99"
    assert validate_answer(broken)["figures_traceable"] is False

    broken = copy.deepcopy(answer)
    broken["figures"][0]["source_ref"] = 1
    assert validate_answer(broken)["figures_traceable"] is False


def test_explanation_cannot_change_grounded_result():
    answer = build_answer("runtime-id", "runtime question", result())
    updated = explain_answer(answer, "해석 초안")
    assert updated["interpretation"] == "해석 초안"

    tampered = copy.deepcopy(answer)
    tampered["figures"][0]["value"] = 99
    with pytest.raises(ValueError):
        explain_answer(tampered, "해석 초안")
