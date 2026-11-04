"""`logs/` JSONL 한 줄: 명세(DEC-20261027-03) 필드·값 출처·넣지 않는 것, 덧붙이기."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from watt_ai.core.block_reason import OUTPUT_CONFLICT
from watt_ai.core.runlog import RunOutcome, append_record, build_record

NOW = datetime(2026, 1, 2, 3, 4, 5, 678000, tzinfo=UTC)
FIELDS = {
    "follow_ups",
    "follow_up_failed",
    "narration",
    "log_version",
    "ts",
    "query_id",
    "question",
    "status",
    "exit_code",
    "error_code",
    "block_reason",
    "answer_file",
    "model",
    "prompt_version",
    "plan_source",
    "fallback_reason",
    "plans",
    "replans",
    "replacements",
    "validation",
    "caveats",
    "latency_ms",
    "llm_latency_ms",
}
VALIDATION = {"schema_ok": True, "figures_traceable": True, "caveats_applied": True, "rule_errors": []}
ANSWER = {
    "status": "partial",
    "answer_summary": "서술 문장",
    "figures": [{"value": 12345.5}],
    "data_caveats": ["MISSING_FACILITY"],
    "validation": VALIDATION,
    "meta": {"latency_ms": 40},
}
PLANS = [{"source": "llm", "calls": [{"tool": "t", "arguments": {"a": 1}, "ok": True, "error_code": None}]}]
TRACE = {
    "plan_source": "llm",
    "model": "m-1",
    "prompt_version": "plan_v9",
    "fallback_reason": None,
    "plans": PLANS,
    "replans": 0,
    "replacements": [],
}


def test_answered_record_has_every_field_and_no_answer_body():
    outcome = RunOutcome("q-1", "합성 질문", 0, 999, answer=ANSWER, trace=TRACE, llm_latency_ms=30)
    record = build_record(outcome, NOW)
    assert set(record) == FIELDS
    assert record["log_version"] == 1 and record["ts"] == "2026-01-02T03:04:05.678Z"
    assert (record["status"], record["exit_code"], record["error_code"]) == ("partial", 0, None)
    assert record["answer_file"] == "q-1.json"
    assert (record["model"], record["prompt_version"], record["plan_source"]) == ("m-1", "plan_v9", "llm")
    assert record["plans"] == PLANS and record["validation"] == VALIDATION
    assert record["caveats"] == ["MISSING_FACILITY"]
    assert (record["latency_ms"], record["llm_latency_ms"]) == (40, 30)  # 답이 있으면 meta 값
    text = json.dumps(record, ensure_ascii=False)
    assert "서술 문장" not in text and "12345.5" not in text


def test_stage_timing_in_trace_is_not_logged():
    # 처리 단계 시간은 검증로그 화면용이다. 로그 명세(DEC-20261027-03)를 바꾸지 않아 run.jsonl 키는 그대로다
    trace = TRACE | {"timing_ms": {"tools": 5, "compose": 7, "validate": 1}}
    record = build_record(RunOutcome("q-1", "합성 질문", 0, 999, answer=ANSWER, trace=trace), NOW)
    assert set(record) == FIELDS


def test_failed_record_without_trace_uses_measured_latency_and_nulls():
    record = build_record(RunOutcome("q-2", "합성 질문", 7, 123, "other_error"), NOW)
    assert set(record) == FIELDS
    assert (record["status"], record["answer_file"], record["validation"]) == (None, None, None)
    assert (record["exit_code"], record["error_code"], record["latency_ms"]) == (7, "other_error", 123)
    assert (record["model"], record["prompt_version"], record["plan_source"]) == ("none", "none", None)
    assert record["plans"] == [] and record["caveats"] == [] and record["llm_latency_ms"] is None


def test_failed_record_keeps_trace():
    trace = {**TRACE, "fallback_reason": "tool_error", "replans": 1}
    record = build_record(RunOutcome("q-3", "합성 질문", 6, 5, "tool_error_exhausted", trace=trace), NOW)
    assert record["status"] is None and record["plans"] == PLANS
    assert record["fallback_reason"] == "tool_error" and record["replans"] == 1


def test_append_adds_one_utf8_line_per_record(tmp_path):
    output = tmp_path / "새 출력"
    append_record(output, {"question": "첫째"})
    append_record(output, {"question": "둘째"})
    raw = (output / "logs" / "run.jsonl").read_bytes().decode("utf-8")
    assert raw == '{"question":"첫째"}\n{"question":"둘째"}\n'


def test_block_reason_is_recorded_and_null_on_success():
    assert build_record(RunOutcome("q", "합성", 0, 1, answer=ANSWER, trace=TRACE), NOW)["block_reason"] is None
    record = build_record(RunOutcome("q", "합성", 4, 1, "output_conflict", block_reason=OUTPUT_CONFLICT), NOW)
    assert record["block_reason"] == OUTPUT_CONFLICT.to_dict()


def test_lone_surrogate_in_llm_argument_is_still_one_valid_line(tmp_path):
    append_record(tmp_path, {"plans": [{"arguments": {"x": "\ud800"}}]})
    line = (tmp_path / "logs" / "run.jsonl").read_bytes().decode("utf-8")
    assert json.loads(line)["plans"][0]["arguments"]["x"] == "\ud800"
