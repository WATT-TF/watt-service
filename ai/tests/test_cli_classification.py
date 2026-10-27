import json
import subprocess
import sys
from pathlib import Path

import pytest

from watt_data.paths import find_data_dir

pytestmark = pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")


ROOT = Path(__file__).resolve().parents[2]


def run_batch(tmp_path: Path, record: bytes) -> tuple[subprocess.CompletedProcess[str], Path]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    input_path = tmp_path / "input.jsonl"
    output_path = tmp_path / "output"
    input_path.write_bytes(record)
    proc = subprocess.run(
        [sys.executable, str(ROOT / "run_batch.py"), "--input", str(input_path), "--output", str(output_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return proc, output_path


def test_in_scope_and_ambiguous_questions_are_not_implemented_without_output(tmp_path):
    for question in ("2024년 발전량을 알려줘", "최근 발전량을 알려줘"):
        record = json.dumps({"query_id": "inside-1", "question": question}, ensure_ascii=False).encode() + b"\n"
        proc, output = run_batch(tmp_path, record)

        assert proc.returncode == 3
        assert json.loads(proc.stderr) == {
            "error_code": "not_implemented",
            "message": "해당 범위의 답변 기능이 아직 구현되지 않았습니다.",
            "query_id": "inside-1",
            "classification": "in_scope" if question.startswith("2024") else "ambiguous",
        }
        assert not output.exists()


def test_malformed_missing_boundary_and_multiline_inputs_are_invalid_without_output(tmp_path):
    records = (
        b'{"query_id":"missing-question"}\n',
        json.dumps({"query_id": "a" * 65, "question": "질문"}, ensure_ascii=False).encode() + b"\n",
        (
            json.dumps({"query_id": "one", "question": "첫 질문"}, ensure_ascii=False).encode()
            + b"\n"
            + json.dumps({"query_id": "two", "question": "둘째 질문"}, ensure_ascii=False).encode()
            + b"\n"
        ),
    )
    for index, record in enumerate(records):
        proc, output = run_batch(tmp_path / str(index), record)

        assert proc.returncode == 2
        error = json.loads(proc.stderr)
        assert error["error_code"] == "invalid_input"
        assert error["classification"] == "invalid"
        assert error["query_id"] is None
        assert not output.exists()


def test_output_conflict_is_non_destructive(tmp_path):
    record = (
        json.dumps({"query_id": "outside-1", "question": "REC 발급 내역을 알려줘"}, ensure_ascii=False).encode() + b"\n"
    )
    first, output = run_batch(tmp_path, record)
    assert first.returncode == 0
    answer_path = output / "outside-1.json"
    original = answer_path.read_bytes()

    second, _ = run_batch(tmp_path, record)
    assert second.returncode == 4
    assert json.loads(second.stderr) == {
        "error_code": "output_conflict",
        "message": "output file already exists",
        "query_id": "outside-1",
        "classification": "out_of_scope",
    }
    assert answer_path.read_bytes() == original
    assert json.loads(answer_path.read_text(encoding="utf-8"))["query_id"] == "outside-1"
