import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

from watt_contracts import schema_path
from watt_data.paths import find_data_dir

pytestmark = pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")


ROOT = Path(__file__).resolve().parents[2]
SCHEMA = schema_path()


def test_out_of_scope_question_produces_schema_valid_refusal(tmp_path):
    query_id = "synthetic-out-of-scope"
    question = "실제 정산 실적을 제공해 주세요."
    input_path = tmp_path / "input.jsonl"
    output_dir = tmp_path / "output"
    input_path.write_text(
        json.dumps({"query_id": query_id, "question": question}, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    proc = subprocess.run(
        [sys.executable, "run_batch.py", "--input", str(input_path), "--output", str(output_dir)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )

    assert proc.returncode == 0
    assert proc.stderr == ""
    files = list(output_dir.glob("*.json"))
    assert [path.name for path in files] == [f"{query_id}.json"]
    answer = json.loads(files[0].read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert not list(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(answer))
    assert {"query_id", "question", "status", "answer_summary", "figures", "evidence", "data_caveats"} <= set(answer)
    assert answer["query_id"] == query_id
    assert answer["question"] == question
    assert answer["status"] == "refused"
    assert answer["figures"] == []
    assert answer["evidence"] == []
    assert answer["data_caveats"] == ["OUT_OF_SCOPE"]
    assert answer["meta"]["model"] == "none"
    assert answer["meta"]["prompt_version"] == "none"
    generated_at = answer["meta"]["generated_at"]
    assert generated_at.endswith("Z")
    datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
    assert answer["meta"]["latency_ms"] >= 0
    assert answer["validation"] == {
        "schema_ok": True,
        "figures_traceable": True,
        "caveats_applied": True,
        "rule_errors": [],
    }
