"""개발용 core 실행(`ext.devcore.run`): `core.pipeline` 흐름 연결, 실패 기록, 리포트·비교. 합성 CSV와 가짜 클라이언트만 쓴다."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from watt_ai.ext.config import ext_llm_settings
from watt_ai.ext.devcore.client import LLMError, RawCall, ToolCallReply
from watt_ai.ext.devcore.planner import ExtLLMPlanner
from watt_ai.ext.devcore.prompt import facility_table, system_prompt
from watt_ai.ext.devcore.run import ask, build_report, compare_markdown, run_all
from watt_contracts import schema_errors


def _fakes():
    path = Path(__file__).with_name("assembly_fakes.py")
    spec = importlib.util.spec_from_file_location("assembly_fakes", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("assembly_fakes", module)
    spec.loader.exec_module(module)
    return module


fx = _fakes()
DAYS = [f"2025-01-{d:02d}" for d in range(1, 32)]
GEN = ("get_generation", {"start_date": "2025-01", "end_date": "2025-01", "facility_ids": ["BR-PV01"]})


class FakeClient:
    model = "fake-model"

    def __init__(self, *replies):
        self.replies = list(replies)

    def complete(self, messages, tools):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _reply(*calls, source="tool_calls"):
    return ToolCallReply(tuple(RawCall(n, a) for n, a in calls), source, 0.05)


@pytest.fixture
def frames(tmp_path):
    return fx.synthetic_frames(tmp_path, DAYS)


def _planner(*replies):
    return ExtLLMPlanner(FakeClient(*replies), "시스템", [])


def test_planned_call_goes_through_core_pipeline(frames):
    item = ask("Q1", "합성 질문", _planner(_reply(GEN)), frames)
    assert item["status"] == "answered" and item["error_code"] is None
    assert schema_errors(item["answer"]) == [] and item["answer"]["meta"]["model"] == "fake-model"
    assert item["attempts"][0]["source"] == "tool_calls" and item["attempts"][0]["calls"][0]["tool"] == "get_generation"
    assert item["replans"] == 0 and item["tool_errors"] == []
    assert item["trace"]["plans"][0]["calls"][0]["tool"] == "get_generation"  # 실행된 호출(백엔드 검증로그용)
    assert item["trace"]["narration"] is None  # 서술기를 안 주면 템플릿


class EchoComposer:
    """가린 초안을 그대로 돌려주는 서술기(검사를 넘는다)."""

    model = "writer"
    prompt_version = "compose_test"

    def compose(self, question, status, draft):
        return draft.text


def test_composer_is_passed_to_core_pipeline(frames):
    item = ask("Q1", "합성 질문", _planner(_reply(GEN)), frames, composer=EchoComposer())
    assert item["trace"]["narration"] == "llm"
    assert item["answer"]["meta"]["model"] == "fake-model+writer"


def test_tool_error_is_replanned_once(frames):
    bad = ("get_generation", {"start_date": "2025-01"})  # end_date 빠짐 → registry ToolError
    item = ask("Q1", "합성 질문", _planner(_reply(bad), _reply(GEN)), frames)
    assert item["status"] == "answered" and item["replans"] == 1
    assert item["tool_errors"][0]["attempt"] == 0 and len(item["attempts"]) == 2


@pytest.mark.parametrize(
    ("reply", "code"),
    [(_reply(), "no_calls"), (LLMError("연결 거부"), "llm_error"), (_reply(source="none"), "no_calls")],
)
def test_failures_are_recorded_not_raised(frames, reply, code):
    item = ask("Q1", "합성 질문", _planner(reply), frames)
    assert item["status"] is None and item["error_code"] == code


def test_report_counts_and_compare(frames):
    planner = _planner(_reply(GEN), _reply(("refuse", {"reason": "item_not_in_data"})), LLMError("x"))
    records = [{"query_id": f"S{n}", "question": "합성 질문"} for n in range(3)]
    settings = ext_llm_settings({"EXT_LLM_BASE_URL": "http://user:pw@127.0.0.1:8002/v1", "EXT_LLM_MODEL": "m"})
    report = build_report(run_all(records, planner, frames), settings, "abc")
    assert report["counts"] == {"answered": 1, "refused": 1, "llm_error": 1}
    assert report["reply_sources"] == {"tool_calls": 2} and report["endpoint"] == "http://127.0.0.1:8002"
    base = {"items": [{"query_id": "S0", "status": "answered", "plan": {"metric": "generation", "operation": "sum"}}]}
    table = compare_markdown(report, base)
    assert table.startswith("status 같음 1/3")
    assert "| S0 | answered | answered | O | generation:sum | get_generation |" in table


def test_prompt_lists_facilities_from_data(frames):
    table = facility_table(frames)
    assert table.startswith("- BR-PV01 | 가나태양광 | 가나 태양광 | 보령발전본부 | 지상형 | 2025-01-01~2025-01-31")
    prompt = system_prompt(frames)
    assert "2023-11-01~2026-08-31" in prompt and table in prompt and "{" not in prompt
