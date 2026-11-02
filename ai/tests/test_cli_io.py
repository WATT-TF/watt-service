"""`cli`는 입출력만: 답 생성(`service.answer`)을 가짜로 바꿔 종료 코드·stderr JSON·파일 쓰기 계약만 본다(제공 원본 없음)."""

from __future__ import annotations

import json
import sys

import pytest

from watt_ai.core import cli
from watt_ai.core.service import AnswerError

ANSWER = {"query_id": "q-1", "status": "answered", "figures": []}


def main(monkeypatch, tmp_path, behaviour):
    source = tmp_path / "in.jsonl"
    source.write_text(json.dumps({"query_id": "q-1", "question": "2025년 1월 합성 질문"}, ensure_ascii=False) + "\n")
    monkeypatch.setattr(cli, "answer", behaviour)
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
    assert not (tmp_path / "out").exists()


def test_second_run_is_output_conflict(monkeypatch, tmp_path):
    assert main(monkeypatch, tmp_path, lambda q, text: dict(ANSWER)) == 0
    assert main(monkeypatch, tmp_path, lambda q, text: dict(ANSWER)) == 4
