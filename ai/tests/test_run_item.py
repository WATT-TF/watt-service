"""Child-run outcomes recorded by the public runner (fake child processes, no provided data)."""

from __future__ import annotations

import hashlib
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
body = Path(args["--body"]) if args["--body"] else None
if body is not None and body.is_dir():
    body = body / (record["query_id"] + ".txt")
if body is not None and body.is_file():
    out.mkdir(parents=True, exist_ok=True)
    (out / (record["query_id"] + ".json")).write_text(body.read_text(encoding="utf-8"), encoding="utf-8")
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


def _command(tmp_path: Path, body: str | Path | None, exit_code: int = 0, sleep: float = 0):
    """Fake ``run_batch``. ``body`` is the answer text, or a folder of ``<query_id>.txt``."""
    script = tmp_path / "fake_child.py"
    script.write_text(FAKE_CHILD, encoding="utf-8")
    body_path = ""
    if isinstance(body, Path):
        body_path = str(body)
    elif body is not None:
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


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity", "1e999", "-1e999"])
def test_non_finite_number_is_a_parse_failure(tmp_path: Path, token: str):
    answer = _valid_answer()
    assert answer["figures"], "예시 답변에 figure가 있어야 한다"
    answer["figures"][0]["value"] = 12345.678
    body = json.dumps(answer, ensure_ascii=False).replace("12345.678", token, 1)
    item = _run(tmp_path, body)
    assert item["outcome"] == "error" and item["figures"] == []
    facts = item["answer_file"]
    assert facts["parsed"] is False and facts["parse_error"] and facts["raw"] == body
    json.dumps(item, allow_nan=False)  # 리포트로 직렬화된다


def _public_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bodies: dict[str, str]) -> tuple[int, dict, list]:
    """Run ``run_public.main`` on twenty synthetic records with fake children."""
    records = [{"query_id": f"TQ-{n:02d}", "question": f"테스트용 입력 {n}"} for n in range(20)]
    input_path = tmp_path / "input.jsonl"
    input_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    body_dir = tmp_path / "bodies"
    body_dir.mkdir()
    for record in records:
        text = bodies.get(record["query_id"], json.dumps(_valid_answer(), ensure_ascii=False))
        (body_dir / f"{record['query_id']}.txt").write_text(text, encoding="utf-8")
    calls: list[str] = []
    versions = run_public._versions
    run_one = run_public._run_one

    class FastPlanner:
        def __init__(self, _path: Path) -> None:
            pass

        def plan(self, _question: str, _query_id: str):
            return type("Plan", (), {"to_dict": lambda self: {"status": "test"}})()

    def counted_versions(path: Path) -> dict:
        calls.append("versions")
        return versions(path)

    def counted_run_one(*args):
        calls.append("run")
        return run_one(*args)

    monkeypatch.setattr(run_public, "QueryPlanner", FastPlanner)
    monkeypatch.setattr(run_public, "_files", lambda: {"00": input_path})
    monkeypatch.setattr(run_public, "_versions", counted_versions)
    monkeypatch.setattr(run_public, "_run_one", counted_run_one)
    monkeypatch.setattr(run_public, "audit_generation_sources", lambda _root, _records: {"skipped": "test"})
    monkeypatch.setattr(run_item, "batch_command", _command(tmp_path, body_dir))
    report_path = tmp_path / "report.json"
    monkeypatch.setattr(sys, "argv", ["run_public", "--input", str(input_path), "--report", str(report_path)])
    code = run_public.main()
    return code, json.loads(report_path.read_text(encoding="utf-8")), calls


def test_one_non_finite_answer_does_not_lose_the_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    answer = _valid_answer()
    answer["figures"][0]["value"] = float("nan")
    code, report, calls = _public_main(tmp_path, monkeypatch, {"TQ-03": json.dumps(answer, ensure_ascii=False)})
    assert code == 1 and report["completed"] is False  # 문항 하나 실패, 리포트는 저장
    by_id = {item["query_id"]: item for item in report["items"]}
    assert by_id["TQ-03"]["outcome"] == "error" and "NaN" in by_id["TQ-03"]["answer_file"]["raw"]
    assert sum(item["outcome"] == "answer" for item in report["items"]) == 19
    assert calls == ["versions", *["run"] * 20, "versions"]  # 버전은 실행 전과 후에 잰다
    assert report["run_environment"]["single_version"] is True
    assert report["code_sha256"] == run_public._code_sha256()


def _test_versions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    """Versions without the provided CSVs (CI has none): a test file stands in for them."""
    input_path = tmp_path / "input.jsonl"
    input_path.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(run_public, "_files", lambda: {"00": input_path})
    return run_public._versions(input_path)


def test_versions_changed_during_run_are_flagged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    before = _test_versions(tmp_path, monkeypatch)
    after = {**before, "code_sha256": "0" * 64, "git_commit": "f" * 40}
    env = run_public._run_environment(before, after)
    assert env["single_version"] is False
    assert env["changed_during_run"] == ["code_sha256", "git_commit"]
    assert env["git_commit"] == before["git_commit"]  # 시작 시점 값을 기록한다


def test_code_hash_covers_subpackages():
    paths = [
        path
        for root in run_public.CODE_ROOTS
        for path in sorted(root.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    ]
    assert any(path.parent not in run_public.CODE_ROOTS for path in paths), "하위 패키지 모듈이 있어야 한다"
    expected = hashlib.sha256(b"".join(hashlib.sha256(p.read_bytes()).hexdigest().encode() for p in paths))
    assert run_public._code_sha256() == expected.hexdigest()


def test_code_hash_covers_prompt_files_but_not_bytecode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / "core"
    (root / "prompts").mkdir(parents=True)
    (root / "__pycache__").mkdir()
    (root / "planner.py").write_text("x = 1\n", encoding="utf-8")
    (root / "prompts" / "plan.md").write_text("v1\n", encoding="utf-8")
    (root / "__pycache__" / "planner.pyc").write_bytes(b"one")
    monkeypatch.setattr(run_public, "CODE_ROOTS", (root,))
    first = run_public._code_sha256()
    (root / "__pycache__" / "planner.pyc").write_bytes(b"two")
    assert run_public._code_sha256() == first  # 캐시는 해시에 들어가지 않는다
    (root / "prompts" / "plan.md").write_text("v2\n", encoding="utf-8")
    assert run_public._code_sha256() != first  # 프롬프트를 바꾸면 해시가 바뀐다


def test_non_utf8_stderr_keeps_the_exit_code(tmp_path: Path):
    script = tmp_path / "broken_stderr.py"
    script.write_text('import sys\nsys.stderr.buffer.write(b"\\xff\\xfe broken\\n")\nsys.exit(3)\n', encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    item = run_item.run_child(RECORD, work, load_schema(), {}, command=lambda _i, _o: [sys.executable, str(script)])
    assert item["process"]["exit_code"] == 3 and item["process"]["timed_out"] is False
    assert item["outcome"] == "error" and "broken" in item["error_message"]


def test_run_environment_separates_requested_models(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LLM_MODEL", "requested-model")
    monkeypatch.delenv("LLM_TOOL_MODEL", raising=False)
    versions = _test_versions(tmp_path, monkeypatch)
    env = run_public._run_environment(versions, versions)
    assert env["requested_llm_models"]["default"] == "requested-model"
    assert env["requested_llm_models"]["tool"] is None
    assert env["time_limit_s"] == run_item.TIME_LIMIT_S
    assert env["schema_sha256"] == run_public._sha256(schema_path())
    assert env["git_commit"] is None or len(env["git_commit"]) == 40
    assert env["single_version"] is True and env["changed_during_run"] == []
