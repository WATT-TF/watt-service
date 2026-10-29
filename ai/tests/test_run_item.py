"""Child-run outcomes recorded by the public runner (fake child processes, no provided data)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

from watt_ai.eval import run_item, run_public
from watt_contracts import load_schema, schema_path

RECORD = {"query_id": "TQ-1", "question": "테스트용 입력"}

FAKE_CHILD = """
import json, sys, time
from pathlib import Path
args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
record = json.loads(Path(args["--input"]).read_text(encoding="utf-8"))
out = Path(args["--output"])
if args["--body"]:
    out.mkdir(parents=True, exist_ok=True)
    (out / (record["query_id"] + ".json")).write_text(Path(args["--body"]).read_text(encoding="utf-8"), encoding="utf-8")
time.sleep(float(args["--sleep"]))
if args["--exit"] != "0":
    print(json.dumps({"error_code": "schema_invalid", "message": "fake failure"}), file=sys.stderr)
sys.exit(int(args["--exit"]))
"""


def _valid_answer() -> dict:
    example = schema_path().parent / "examples" / "06_answer_example_answered.json"
    answer = json.loads(example.read_text(encoding="utf-8"))
    answer["query_id"] = RECORD["query_id"]
    return answer


def _command(tmp_path: Path, body: str | None, exit_code: int = 0, sleep: float = 0):
    script = tmp_path / "fake_child.py"
    script.write_text(FAKE_CHILD, encoding="utf-8")
    body_path = ""
    if body is not None:
        (tmp_path / "body.txt").write_text(body, encoding="utf-8")
        body_path = str(tmp_path / "body.txt")

    def build(input_path: Path, output_dir: Path) -> list[str]:
        return [sys.executable, str(script), "--input", str(input_path), "--output", str(output_dir),
                "--body", body_path, "--exit", str(exit_code), "--sleep", str(sleep)]  # fmt: skip

    return build


def _run(tmp_path: Path, body: str | None, exit_code: int = 0, sleep: float = 0, limit: float = 30) -> dict:
    work = tmp_path / "work"
    work.mkdir()
    command = _command(tmp_path, body, exit_code, sleep)
    return run_item.run_child(RECORD, work, load_schema(), {}, command=command, time_limit_s=limit)


def test_valid_answer_keeps_raw_file_and_recorded_model(tmp_path: Path):
    body = json.dumps(_valid_answer(), ensure_ascii=False)
    item = _run(tmp_path, body)
    assert item["outcome"] == "answer" and item["status"] == _valid_answer()["status"]
    assert item["process"] == {"exit_code": 0, "timed_out": False, "elapsed_ms": item["latency_ms"]}
    facts = item["answer_file"]
    assert facts["exists"] and facts["parsed"] and facts["schema_valid"] and facts["raw"] == body
    assert item["recorded_model"] == _valid_answer()["meta"]["model"]


def test_schema_invalid_answer_is_preserved(tmp_path: Path):
    answer = _valid_answer()
    del answer["status"]
    body = json.dumps(answer, ensure_ascii=False)
    item = _run(tmp_path, body)
    assert item["outcome"] == "error" and item["status"] is None and item["figures"] == []
    assert item["error_message"].startswith("answer schema validation failed")
    facts = item["answer_file"]
    assert facts["parsed"] is True and facts["schema_valid"] is False and facts["schema_errors"]
    assert facts["raw"] == body
    assert item["recorded_model"] == answer["meta"]["model"]


def test_nonzero_exit_still_reads_the_answer_file(tmp_path: Path):
    item = _run(tmp_path, json.dumps(_valid_answer(), ensure_ascii=False), exit_code=5)
    assert item["outcome"] == "error" and item["error_code"] == "other_error"
    assert item["error_message"] == "fake failure"
    assert item["process"]["exit_code"] == 5 and item["process"]["timed_out"] is False
    assert item["answer_file"]["exists"] and item["answer_file"]["schema_valid"] is True


def test_file_written_before_timeout_is_kept_for_diagnosis_only(tmp_path: Path):
    item = _run(tmp_path, json.dumps(_valid_answer(), ensure_ascii=False), sleep=10, limit=1)
    assert item["outcome"] == "error" and item["error_code"] == "timeout" and item["status"] is None
    assert item["process"]["timed_out"] is True and item["process"]["exit_code"] is None
    assert item["process"]["elapsed_ms"] >= 1000
    assert item["latency_ms"] == 1000  # 평가용 시간 = 제한시간
    assert item["answer_file"]["exists"] and item["answer_file"]["schema_valid"] is True


@pytest.mark.parametrize("exit_code", [7, 0])
def test_no_answer_file(tmp_path: Path, exit_code: int):
    item = _run(tmp_path, None, exit_code=exit_code)
    assert item["outcome"] == "error"
    assert item["process"]["exit_code"] == exit_code
    assert item["answer_file"]["exists"] is False and item["answer_file"]["raw"] is None
    assert item["recorded_model"] is None


def test_unparseable_answer_file_keeps_raw_text(tmp_path: Path):
    item = _run(tmp_path, "{not json")
    assert item["outcome"] == "error" and item["error_message"].startswith("invalid answer JSON")
    facts = item["answer_file"]
    assert facts["exists"] is True and facts["parsed"] is False and facts["parse_error"]
    assert facts["raw"] == "{not json" and facts["schema_valid"] is None


def test_parent_planning_time_is_not_measured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    class SlowPlanner:
        def __init__(self, _path: Path) -> None:
            pass

        def plan(self, _question: str, _query_id: str):
            time.sleep(1.5)
            return type("Plan", (), {"to_dict": lambda self: {"status": "test"}})()

    body = json.dumps(_valid_answer(), ensure_ascii=False)
    monkeypatch.setattr(run_public, "QueryPlanner", SlowPlanner)
    monkeypatch.setattr(run_public, "_files", lambda: {"00": tmp_path})
    monkeypatch.setattr(run_item, "batch_command", _command(tmp_path, body))
    work = tmp_path / "work"
    work.mkdir()
    item = run_public._run_one(RECORD, work, load_schema())
    assert item["outcome"] == "answer" and item["classification"] == "test"
    assert item["latency_ms"] == item["process"]["elapsed_ms"] < 1500


def test_recorded_models_keep_missing_apart_from_none():
    def item(parsed: bool, model: str | None) -> dict:
        return {"answer_file": {"parsed": parsed}, "recorded_model": model}

    items = [item(True, "none"), item(True, "m-a"), item(True, "m-a"), item(True, None), item(False, None)]
    items.append({"answer_file": None, "recorded_model": None})
    assert run_public._recorded_models(items) == {"by_model": {"m-a": 2, "none": 1}, "unrecorded": 1, "no_answer": 2}


def test_run_environment_separates_requested_models(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LLM_MODEL", "requested-model")
    monkeypatch.delenv("LLM_TOOL_MODEL", raising=False)
    env = run_public._run_environment()
    assert env["requested_llm_models"]["default"] == "requested-model"
    assert env["requested_llm_models"]["tool"] is None
    assert env["time_limit_s"] == run_item.TIME_LIMIT_S
    assert env["schema_sha256"] == run_public._sha256(schema_path())
    assert env["git_commit"] is None or len(env["git_commit"]) == 40
