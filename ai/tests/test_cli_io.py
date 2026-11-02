"""`cli`는 입출력만: 답 생성(`service.answer`)을 가짜로 바꿔 종료 코드·stderr JSON·파일 쓰기 계약만 본다(제공 원본 없음)."""

from __future__ import annotations

import json
import sys

import pytest

from watt_ai.core import cli
from watt_ai.core.block_reason import INTERNAL_ERROR, BlockReason
from watt_ai.core.service import AnswerError, AnswerRun

ANSWER = {
    "query_id": "q-1",
    "status": "answered",
    "figures": [],
    "data_caveats": [],
    "validation": {"schema_ok": True},
    "meta": {"latency_ms": 7},
}


def main(monkeypatch, tmp_path, behaviour):
    source = tmp_path / "in.jsonl"
    source.write_text(json.dumps({"query_id": "q-1", "question": "2025년 1월 합성 질문"}, ensure_ascii=False) + "\n")
    monkeypatch.setattr(cli, "answer_run", lambda q, text: AnswerRun(behaviour(q, text), {}, None))
    monkeypatch.setattr(sys, "argv", ["run_batch", "--input", str(source), "--output", str(tmp_path / "out")])
    return cli.main()


def test_success_writes_one_answer_file(monkeypatch, tmp_path):
    assert main(monkeypatch, tmp_path, lambda q, text: dict(ANSWER)) == 0
    assert json.loads((tmp_path / "out" / "q-1.json").read_text(encoding="utf-8")) == ANSWER


@pytest.mark.parametrize(("code", "exit_code"), [("tool_error_exhausted", 6), ("no_calls", 8), ("not_implemented", 3)])
def test_answer_errors_become_stderr_json_and_exit_code(monkeypatch, tmp_path, capfdbinary, code, exit_code):
    def fail(query_id, question):
        raise AnswerError(code, "합성 실패", "in_scope", exit_code)

    assert main(monkeypatch, tmp_path, fail) == exit_code
    error = json.loads(capfdbinary.readouterr().err.decode("utf-8"))
    assert error == {"error_code": code, "message": "합성 실패", "query_id": "q-1", "classification": "in_scope"}
    assert [path.name for path in (tmp_path / "out").iterdir()] == ["logs"]  # 답 파일 없음, 로그 1줄만


def test_second_run_is_output_conflict(monkeypatch, tmp_path):
    assert main(monkeypatch, tmp_path, lambda q, text: dict(ANSWER)) == 0
    assert main(monkeypatch, tmp_path, lambda q, text: dict(ANSWER)) == 4


def log_lines(tmp_path):
    return [json.loads(line) for line in (tmp_path / "out" / "logs" / "run.jsonl").read_text("utf-8").splitlines()]


def test_success_appends_one_log_line(monkeypatch, tmp_path):
    assert main(monkeypatch, tmp_path, lambda q, text: dict(ANSWER)) == 0
    [line] = log_lines(tmp_path)
    assert (line["query_id"], line["status"], line["exit_code"]) == ("q-1", "answered", 0)
    assert (line["answer_file"], line["error_code"], line["latency_ms"]) == ("q-1.json", None, 7)


def test_failure_logs_one_line_with_trace_and_measured_latency(monkeypatch, tmp_path):
    def fail(query_id, question):
        error = AnswerError("tool_error_exhausted", "합성 실패", "in_scope", 6, {"replans": 1, "plans": []})
        error.llm_latency_ms = 11
        raise error

    assert main(monkeypatch, tmp_path, fail) == 6
    [line] = log_lines(tmp_path)
    assert (line["status"], line["answer_file"], line["validation"]) == (None, None, None)
    assert (line["exit_code"], line["error_code"]) == (6, "tool_error_exhausted")
    assert (line["replans"], line["llm_latency_ms"]) == (1, 11) and line["latency_ms"] >= 0


def test_output_conflict_logs_a_line_without_answer_file(monkeypatch, tmp_path):
    behaviour = lambda q, text: dict(ANSWER)  # noqa: E731
    assert main(monkeypatch, tmp_path, behaviour) == 0
    assert main(monkeypatch, tmp_path, behaviour) == 4
    first, second = log_lines(tmp_path)
    assert first["exit_code"] == 0
    assert (second["exit_code"], second["error_code"], second["answer_file"]) == (4, "output_conflict", None)


def test_invalid_input_writes_no_log(monkeypatch, tmp_path):
    source = tmp_path / "in.jsonl"
    source.write_text("{}\n")
    monkeypatch.setattr(sys, "argv", ["run_batch", "--input", str(source), "--output", str(tmp_path / "out")])
    assert cli.main() == 2
    assert not (tmp_path / "out").exists()


def test_log_write_failure_keeps_answer_and_exit_code(monkeypatch, tmp_path, capfdbinary):
    def broken(output, record):
        raise OSError("합성 디스크 오류")

    monkeypatch.setattr(cli, "append_record", broken)
    assert main(monkeypatch, tmp_path, lambda q, text: dict(ANSWER)) == 0
    assert (tmp_path / "out" / "q-1.json").exists()
    assert json.loads(capfdbinary.readouterr().err.decode("utf-8"))["error_code"] == "log_write_failed"


def test_log_write_failure_keeps_error_json_as_last_stderr_line(monkeypatch, tmp_path, capfdbinary):
    def broken(output, record):
        raise OSError("합성 디스크 오류")

    def fail(query_id, question):
        raise AnswerError("no_calls", "합성 실패", "in_scope", 8)

    monkeypatch.setattr(cli, "append_record", broken)
    assert main(monkeypatch, tmp_path, fail) == 8
    last = capfdbinary.readouterr().err.decode("utf-8").splitlines()[-1]
    assert json.loads(last)["error_code"] == "no_calls"


def test_malformed_answer_for_log_keeps_exit_code(monkeypatch, tmp_path, capfdbinary):
    assert main(monkeypatch, tmp_path, lambda q, text: {"query_id": "q-1", "status": "answered"}) == 0
    assert (tmp_path / "out" / "q-1.json").exists()
    assert json.loads(capfdbinary.readouterr().err.decode("utf-8"))["error_code"] == "log_write_failed"


def test_unexpected_log_error_keeps_exit_code(monkeypatch, tmp_path, capfdbinary):
    def broken(output, record):
        raise RecursionError("합성 중첩")

    monkeypatch.setattr(cli, "append_record", broken)
    assert main(monkeypatch, tmp_path, lambda q, text: dict(ANSWER)) == 0
    assert json.loads(capfdbinary.readouterr().err.decode("utf-8"))["error_code"] == "log_write_failed"


def test_failure_log_carries_block_reason_and_stderr_uses_its_text(monkeypatch, tmp_path, capfdbinary):
    reason = BlockReason("no_plan", "합성 사유")

    def fail(query_id, question):
        raise AnswerError("no_calls", reason.text, "in_scope", 8, block_reason=reason)

    assert main(monkeypatch, tmp_path, fail) == 8
    assert log_lines(tmp_path)[0]["block_reason"] == {"code": "no_plan", "text": "합성 사유"}
    assert json.loads(capfdbinary.readouterr().err.decode("utf-8"))["message"] == "합성 사유"


def test_internal_error_text_has_no_exception_message(monkeypatch, tmp_path):
    def fail(query_id, question):
        raise AnswerError("other_error", "/비밀/경로/파일.csv", "in_scope", 7, block_reason=INTERNAL_ERROR)

    assert main(monkeypatch, tmp_path, fail) == 7
    assert "/비밀" not in (tmp_path / "out" / "logs" / "run.jsonl").read_text(encoding="utf-8")


def test_lone_surrogate_in_message_keeps_stderr_json_and_exit_code(monkeypatch, tmp_path, capfdbinary):
    def fail(query_id, question):
        raise AnswerError("other_error", "합성 \ud800", "in_scope", 7)

    assert main(monkeypatch, tmp_path, fail) == 7
    assert json.loads(capfdbinary.readouterr().err.decode("utf-8"))["error_code"] == "other_error"
