"""LLM 서술(`core.composer`)과 흐름 연결. 가짜 클라이언트·합성 CSV만 쓴다."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

from watt_ai.core.composer import LLMComposer, apply_narration, narrate
from watt_ai.core.config import LLMSettings
from watt_ai.core.llm import LLMError, ToolCallReply
from watt_ai.core.pipeline import run
from watt_ai.core.planning import Plan, PlannedCall
from watt_ai.core.service import composer_for
from watt_ai.core.summary import SummaryParts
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


class FakeClient:
    """받은 초안의 자리표시자를 `rewrite`로 다시 쓴다. 받은 메시지를 기록한다."""

    def __init__(self, rewrite, model: str = "writer") -> None:
        self.rewrite, self._model, self.messages = rewrite, model, []

    @property
    def model(self) -> str:
        return self._model

    def complete(self, messages, tools, *, timeout_s=None):
        self.messages.append(messages)
        if isinstance(self.rewrite, Exception):
            raise self.rewrite
        # 초안은 user 틀의 `<이름>: {draft}` 줄 중 마지막 것(틀 뒤에 `출력:` 같은 빈 칸이 올 수 있다)
        line = next(x for x in reversed(messages[-1]["content"].splitlines()) if ": " in x)
        draft = line.split(": ", 1)[1]
        return ToolCallReply((), "none", self._model, 0.0, self.rewrite(draft))


class OnePlan:
    def plan(self, question, feedback=()):
        call = PlannedCall(
            "get_generation", {"start_date": "2025-01", "end_date": "2025-01", "facility_ids": ["BR-PV01"]}
        )
        return Plan((call,), "llm", "planner", "plan_v2")


@pytest.fixture
def frames(tmp_path):
    return fx.synthetic_frames(tmp_path, DAYS)


def _answer(summary: str) -> dict:
    return {
        "question": "합성 질문",
        "status": "answered",
        "answer_summary": summary,
        "meta": {"model": "planner", "prompt_version": "plan_v2"},
    }


def _narrate(answer: dict, composer, accepts=lambda a: True, tail: str = ""):
    """요약 전체가 `head`(+ `tail`)인 답으로 서술한다."""
    head = answer["answer_summary"].removesuffix(tail).strip()
    return narrate(answer, SummaryParts(head, tail), composer, accepts)


def test_narrate_uses_rewritten_text_when_accepted():
    composer = LLMComposer.from_client(FakeClient(lambda d: d.replace("합계 ", "합계는 ")))
    narration = _narrate(_answer("합계 1,234 kWh입니다."), composer)
    assert (narration.summary, narration.outcome) == ("합계는 1,234 kWh입니다.", "llm")


@pytest.mark.parametrize(
    ("rewrite", "outcome"),
    [
        (lambda d: "합계 약 1,200 kWh입니다.", "template:stray_digit"),
        (lambda d: "합계를 확인했습니다.", "template:dropped_placeholder"),
        (LLMError("timeout", "느림"), "template:timeout"),
    ],
)
def test_narrate_falls_back_to_template(rewrite, outcome):
    composer = LLMComposer.from_client(FakeClient(rewrite))
    narration = _narrate(_answer("합계 1,234 kWh입니다."), composer)
    assert (narration.summary, narration.outcome) == ("합계 1,234 kWh입니다.", outcome)


def test_narrate_falls_back_when_validation_rejects():
    composer = LLMComposer.from_client(FakeClient(lambda d: d))
    assert _narrate(_answer("합계 1,234 kWh입니다."), composer, lambda a: False).outcome == "template:rejected"


def test_composer_sees_no_digits_but_placeholders():
    client = FakeClient(lambda d: d)
    _narrate(_answer("2025년 1월 BR-PV01 합계 1,234 kWh입니다."), LLMComposer.from_client(client))
    user = client.messages[0][-1]["content"]
    assert not re.search(r"\d", re.sub(r"\[\[\d+\]\]", "", user))
    assert "1,234" not in user and "BR-PV01" not in user and "[[1]] 합계 [[2]]입니다." in user


def test_tail_is_kept_verbatim_and_not_sent():
    client = FakeClient(lambda d: d.replace("합계 ", "합계는 "))
    tail = "산식: 합계. 데이터 한계: 정산액은 실제 정산액이 아닌 추정치입니다."
    narration = _narrate(_answer(f"합계 1,234 kWh입니다. {tail}"), LLMComposer.from_client(client), tail=tail)
    assert "산식" not in client.messages[0][-1]["content"] and "데이터 한계" not in client.messages[0][-1]["content"]
    assert narration.summary == f"합계는 1,234 kWh입니다. {tail}"


def test_question_is_not_sent_by_current_prompt():
    client = FakeClient(lambda d: d)
    _narrate({**_answer("합계 1 kWh입니다."), "question": "합성 질문 2025년"}, LLMComposer.from_client(client))
    assert "합성 질문" not in client.messages[0][-1]["content"]


@pytest.mark.parametrize("status", ["partial", "refused"])
def test_partial_and_refused_keep_template_without_calling(status):
    client = FakeClient(lambda d: d)
    narration = _narrate({**_answer("사유입니다."), "status": status}, LLMComposer.from_client(client))
    assert (narration.summary, narration.outcome, client.messages) == ("사유입니다.", "template:skipped", [])


@pytest.mark.parametrize(
    ("rewrite", "outcome"), [(lambda d: d, "llm"), (lambda d: "없음", "template:dropped_placeholder")]
)
def test_apply_narration_marks_configuration_whatever_the_outcome(rewrite, outcome):
    answer = _answer("합계 1 kWh입니다.")
    composer = LLMComposer.from_client(FakeClient(rewrite))
    assert apply_narration(answer, _narrate(answer, composer), composer) == outcome
    assert answer["meta"] == {"model": "planner+writer", "prompt_version": "plan_v2+compose_v2"}


def test_pipeline_answer_with_composer_passes_schema_and_trace(frames):
    composer = LLMComposer.from_client(FakeClient(lambda d: d.replace("합계 ", "합계는 ")))
    result = run("Q1", "합성 질문", OnePlan(), frames, composer=composer)
    answer = result.answer
    assert result.trace.narration == "llm" and "합계는 " in answer["answer_summary"]
    assert schema_errors(answer) == [] and answer["validation"]["figures_traceable"]
    assert answer["meta"]["prompt_version"] == "plan_v2+compose_v2"


def test_pipeline_keeps_template_when_composer_fails(frames):
    template = run("Q1", "합성 질문", OnePlan(), frames).answer["answer_summary"]
    composer = LLMComposer.from_client(FakeClient(lambda d: "발전량은 99 kWh입니다."))
    result = run("Q1", "합성 질문", OnePlan(), frames, composer=composer)
    assert result.trace.narration == "template:stray_digit"
    assert result.answer["answer_summary"] == template


def _settings(composer: str) -> LLMSettings:
    return LLMSettings("http://llm", "base", "", 0.0, 60.0, {"tool": "", "composer": composer, "verifier": ""})


def test_composer_only_when_composer_model_is_set():
    assert composer_for(_settings("")) is None
    composer = composer_for(_settings("writer"))
    assert composer is not None and composer.model == "writer"
