from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from watt_ai.eval import run_public as run_public_answers
from watt_data.paths import find_data_dir, public_questions_path

pytestmark = pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")


ROOT = Path(__file__).resolve().parents[2]


def _public_file() -> Path:
    return public_questions_path()


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _report_sha(report: dict) -> str:
    unsigned = dict(report)
    unsigned.pop("report_sha256")
    return hashlib.sha256(_canonical(unsigned)).hexdigest()


def _expected_data_sha() -> str:
    files = run_public_answers._files()
    return hashlib.sha256(
        b"".join(run_public_answers._sha256(path).encode() for _, path in sorted(files.items()))
    ).hexdigest()


def _expected_code_sha() -> str:
    files = [
        path
        for root in run_public_answers.CODE_ROOTS
        for path in sorted(root.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    ]
    return hashlib.sha256(b"".join(run_public_answers._sha256(path).encode() for path in files)).hexdigest()


def _run(report: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "watt_ai.eval.run_public",
            "--input",
            str(_public_file()),
            "--report",
            str(report),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


def test_public_runs_are_semantically_reproducible_and_hashes_are_verifiable(
    tmp_path: Path,
):
    first_path, second_path = tmp_path / "first.json", tmp_path / "second.json"
    first_proc, second_proc = _run(first_path), _run(second_path)
    assert first_proc.returncode == second_proc.returncode == 0

    first, second = (json.loads(path.read_text(encoding="utf-8")) for path in (first_path, second_path))
    assert first["completed"] is second["completed"] is True
    assert first["semantic_digest"] == second["semantic_digest"]

    input_path = _public_file()
    expected_input_sha = run_public_answers._sha256(input_path)
    expected_data_sha = _expected_data_sha()
    expected_code_sha = _expected_code_sha()
    for report in (first, second):
        assert report["report_sha256"] == _report_sha(report)
        assert report["input_sha256"] == expected_input_sha
        assert report["data_sha256"] == expected_data_sha
        assert report["code_sha256"] == expected_code_sha


def test_existing_report_is_not_overwritten(tmp_path: Path):
    report_path = tmp_path / "report.json"
    assert _run(report_path).returncode == 0
    original = report_path.read_bytes()

    conflict = _run(report_path)
    assert conflict.returncode == 4
    assert report_path.read_bytes() == original


def test_report_publication_works_in_pytest_sandbox(tmp_path: Path):
    """Regression: restricted Windows paths may deny os.link creation."""
    report_path = tmp_path / "sandbox-report.json"
    proc = _run(report_path)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(report_path.read_text(encoding="utf-8"))["completed"] is True


def test_collect_logs_joins_item_logs_in_input_order(tmp_path: Path):
    for query_id in ("b", "a"):
        directory = tmp_path / "outputs" / query_id / "logs"
        directory.mkdir(parents=True)
        (directory / "run.jsonl").write_bytes(f'{{"query_id":"{query_id}"}}\n'.encode())
    records = [{"query_id": "b"}, {"query_id": "timed-out"}, {"query_id": "a"}]
    assert run_public_answers._collect_logs(tmp_path, records) == b'{"query_id":"b"}\n{"query_id":"a"}\n'
