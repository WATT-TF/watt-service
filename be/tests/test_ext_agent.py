"""ExtAgent: 확장 계획기 결과를 답·실패·규칙 기반 대체로 나누고 run_log 를 남기는지. devcore 실행은 가짜로 바꾼다."""

from types import SimpleNamespace

import pytest

import watt_ai.ext.devcore.run as devcore_run
import watt_data.query.frames as frames_mod
from watt_be.api_common import get_agent
from watt_be.ports import AgentFailure, ExtAgent, InProcessAgent, run_log_of
from watt_be.settings import PLAN_TIMEOUT_S, SettingsError, check_startup, load_settings

ANSWER = {"status": "answered", "meta": {"model": "fake-model", "prompt_version": "plan_v0"}}
RULE_ANSWER = {"status": "answered", "meta": {"model": "none"}}
ATTEMPT = {"source": "tool_calls", "latency_ms": 40, "calls": [{"tool": "get_generation", "args": {}}]}


class RuleAgent:
    def __init__(self):
        self.asked = []

    def ask(self, query_id, question):
        self.asked.append(question)
        return RULE_ANSWER


@pytest.fixture
def devcore(monkeypatch):
    """devcore.run.ask 가 돌려줄 기록을 정한다."""
    state = {}
    monkeypatch.setattr(frames_mod, "load_frames", lambda: "frames")
    monkeypatch.setattr(
        devcore_run, "build_planner", lambda frames, settings, version: SimpleNamespace(prompt_version="plan_v0")
    )
    monkeypatch.setattr(devcore_run, "ask", lambda query_id, question, planner, frames, composer: state["item"])
    return state


def test_composer_from_llm_settings_is_passed_to_devcore(monkeypatch, devcore):
    """서술기는 InProcessAgent와 같은 설정(LLM_COMPOSER_MODEL)으로 만들어 넘긴다."""
    import watt_ai.core.service as service

    writer = object()
    seen = {}
    monkeypatch.setattr(service, "composer_for", lambda settings: writer)

    def fake_ask(query_id, question, planner, frames, composer):
        seen["composer"] = composer
        return _item(status="answered", replans=0, answer=ANSWER, tool_errors=[])

    monkeypatch.setattr(devcore_run, "ask", fake_ask)
    ExtAgent(settings=None, fallback=RuleAgent()).ask("q1", "질문")
    assert seen["composer"] is writer


def _item(**extra):
    return {"status": None, "error_code": None, "error": None, "latency_ms": 120, "attempts": [ATTEMPT], **extra}


def test_answer_from_llm_planner_with_run_log(devcore):
    devcore["item"] = _item(status="answered", replans=0, answer=ANSWER, tool_errors=[])
    agent = ExtAgent(settings=None, fallback=RuleAgent())
    assert agent.ask("q1", "질문") == ANSWER
    log = run_log_of(agent)
    assert log["planner"] == "llm" and log["prompt_version"] == "plan_v0" and log["replans"] == 0
    assert log["attempts"] == [ATTEMPT]
    assert log["timing_ms"] == {"plan": 40, "tools": None, "compose": None, "validate": None}  # 화면 L3 4칸
    assert "fallback" not in log


# DEC-20261027-03 예비 경로 발동 조건: 접속 실패·시간 초과(llm_error), 형식 불량·빈 계획(no_calls), 재계획 뒤 도구 오류
@pytest.mark.parametrize("code", ["llm_error", "no_calls", "tool_error"])
def test_first_stage_plan_failure_falls_back_to_rules(devcore, code):
    devcore["item"] = _item(error_code=code, error="합성 오류")
    rule = RuleAgent()
    agent = ExtAgent(settings=None, fallback=rule)
    assert agent.ask("q1", "질문") == RULE_ANSWER and rule.asked == ["질문"]
    log = run_log_of(agent)
    assert log["planner"] == "rules" and log["fallback"] == {"error_code": code, "error": "합성 오류"}


def test_no_llm_reply_leaves_plan_time_empty(devcore):
    # 접속 전 실패처럼 LLM 응답 기록이 없으면 0초가 아니라 칸이 없다(화면은 "단계 기록 없음")
    devcore["item"] = _item(error_code="llm_error", error="접속 실패", attempts=[])
    agent = ExtAgent(settings=None, fallback=RuleAgent())
    agent.ask("q1", "질문")
    assert "timing_ms" not in run_log_of(agent)


def test_fallback_llm_time_is_added_to_plan(devcore):
    # 대체 경로(core)도 LLM 계획기를 불렀으면 그 시간까지 계획 시간이다
    devcore["item"] = _item(error_code="no_calls", error="빈 계획")
    rule = RuleAgent()
    rule.run_log = {"timing_ms": {"plan": 300, "tools": None, "compose": None, "validate": None}}
    agent = ExtAgent(settings=None, fallback=rule)
    agent.ask("q1", "질문")
    assert run_log_of(agent)["timing_ms"]["plan"] == 340


def test_rules_failure_is_not_retried(devcore):
    # 규칙 해석기는 문항당 1회. 그것도 실패하면 그 실패가 그대로 나간다
    devcore["item"] = _item(error_code="no_calls", error="빈 계획")

    class FailingRule:
        def ask(self, query_id, question):
            raise AgentFailure("not_implemented", "규칙으로도 못 함")

    with pytest.raises(AgentFailure) as exc:
        ExtAgent(settings=None, fallback=FailingRule()).ask("q1", "질문")
    assert exc.value.code == "not_implemented"


def test_all_tools_are_implemented():
    # not_implemented 도구 오류는 규칙 해석기로 넘기지 말고 바로 차단해야 한다. 지금은 tool_error 를 모두 넘기므로,
    # 구현 안 된 도구가 생기면 ExtAgent 가 도구 오류 코드를 구분해야 한다(이 테스트가 그때 깨진다)
    from watt_data.query import registry

    assert [t for t in registry.TOOLS if t.run is None] == []


@pytest.mark.parametrize("code", ["not_traceable", "schema_invalid", "other_error"])
def test_planning_failure_is_not_hidden_by_rule(devcore, code):
    devcore["item"] = _item(error_code=code, error="합성 오류")
    rule = RuleAgent()
    agent = ExtAgent(settings=None, fallback=rule)
    with pytest.raises(AgentFailure) as exc:
        agent.ask("q1", "질문")
    assert exc.value.code == code and rule.asked == []
    assert run_log_of(agent)["attempts"] == [ATTEMPT]


def _env(monkeypatch, **values):
    monkeypatch.setenv("EXT_LLM_BASE_URL", "http://ext.invalid/v1")
    monkeypatch.setenv("EXT_LLM_MODEL", "ext-model")
    monkeypatch.setenv("WATT_SESSION_SECRET", "x" * 32)
    for name in ("WATT_AGENT_PLANNER", "EXT_LLM_TIMEOUT_S", "EXT_LLM_EXTRA_BODY", "EXT_PLAN_PROMPT_VERSION"):
        monkeypatch.delenv(name, raising=False)
    for name, value in values.items():
        monkeypatch.setenv(name, value)


def test_planner_defaults_to_rule(monkeypatch):
    _env(monkeypatch)
    settings = load_settings()
    assert settings.planner == "rule" and isinstance(get_agent(settings), InProcessAgent)


def test_llm_planner_uses_ext_settings(monkeypatch):
    _env(monkeypatch, WATT_AGENT_PLANNER="llm")
    settings = load_settings()
    check_startup(settings)
    agent = get_agent(settings)
    assert isinstance(agent, ExtAgent) and agent._settings.model == "ext-model"
    # 계획 2번이 FE 120초 제한 안에 들어가게 api 기본 제한 시간은 devcore 기본(120초)보다 짧다
    assert settings.ext_planner.timeout_s == PLAN_TIMEOUT_S < 60


def test_timeout_from_env(monkeypatch):
    _env(monkeypatch, EXT_LLM_TIMEOUT_S="20")
    assert load_settings().ext_planner.timeout_s == 20


def test_unknown_planner_stops_startup(monkeypatch):
    _env(monkeypatch, WATT_AGENT_PLANNER="gpt")
    with pytest.raises(SettingsError):
        check_startup(load_settings())


def test_bad_extra_body_is_settings_error(monkeypatch):
    _env(monkeypatch, EXT_LLM_EXTRA_BODY="[1]")
    with pytest.raises(SettingsError):
        load_settings()


def test_unknown_prompt_version_stops_llm_startup(monkeypatch):
    # 프롬프트 판이 없으면 첫 질문이 아니라 기동 때 멈춘다. 규칙 기반이면 판을 보지 않는다
    _env(monkeypatch, WATT_AGENT_PLANNER="llm", EXT_PLAN_PROMPT_VERSION="plan_v9")
    with pytest.raises(SettingsError):
        check_startup(load_settings())
    _env(monkeypatch, EXT_PLAN_PROMPT_VERSION="plan_v9")
    check_startup(load_settings())


# 도구 호출 표(검증로그 L3): core 추적 기록을 run_log 에 남긴다
OK_CALL = {"tool": "get_generation", "arguments": {"start_date": "2025-01-01"}, "ok": True}
TRACE = {"plan_source": "llm", "plans": [{"source": "llm", "calls": [OK_CALL]}], "follow_ups": 0}
RULE_TRACE = {"plan_source": "rules", "plans": [{"source": "rules", "calls": [{**OK_CALL, "tool": "get_utilization"}]}]}


def test_llm_trace_becomes_tool_calls(devcore):
    devcore["item"] = _item(status="answered", replans=0, answer=ANSWER, tool_errors=[], trace=TRACE)
    agent = ExtAgent(settings=None, fallback=RuleAgent())
    agent.ask("q1", "질문")
    log = run_log_of(agent)
    assert [c["tool"] for c in log["tool_calls"]] == ["get_generation"] and log["plans"] == TRACE["plans"]
    assert log["attempts"] == [ATTEMPT]  # LLM 응답 기록은 그대로


def test_fallback_tool_calls_come_from_rules_run(devcore):
    devcore["item"] = _item(error_code="no_calls", error="빈 계획", trace=TRACE)
    rule = RuleAgent()
    rule.run_log = {"plans": RULE_TRACE["plans"], "tool_calls": [{"tool": "get_utilization"}]}
    agent = ExtAgent(settings=None, fallback=rule)
    agent.ask("q1", "질문")
    log = run_log_of(agent)
    assert log["tool_calls"] == [{"tool": "get_utilization"}] and log["plans"] == RULE_TRACE["plans"]
    assert log["planner"] == "rules" and log["attempts"] == [ATTEMPT]


def test_in_process_agent_keeps_trace(monkeypatch):
    import watt_ai.core.cli as core_cli
    from watt_ai.core.cli import AnswerError

    run = SimpleNamespace(answer=RULE_ANSWER, trace=RULE_TRACE, llm_latency_ms=None)
    monkeypatch.setattr(core_cli, "answer_run", lambda q, text: run)
    agent = InProcessAgent()
    assert agent.ask("q1", "질문") == RULE_ANSWER
    assert [c["tool"] for c in run_log_of(agent)["tool_calls"]] == ["get_utilization"]

    def fail(q, text):
        raise AnswerError("tool_error", "합성 실패", None, 6, trace=RULE_TRACE)

    monkeypatch.setattr(core_cli, "answer_run", fail)
    failing = InProcessAgent()
    with pytest.raises(AgentFailure):
        failing.ask("q1", "질문")
    assert run_log_of(failing)["plans"] == RULE_TRACE["plans"]  # 실패해도 어디까지 했는지 남긴다


def test_in_process_agent_keeps_llm_plan_time(monkeypatch):
    import watt_ai.core.cli as core_cli
    from watt_ai.core.cli import AnswerError

    run = SimpleNamespace(answer=RULE_ANSWER, trace=RULE_TRACE, llm_latency_ms=1200)
    monkeypatch.setattr(core_cli, "answer_run", lambda q, text: run)
    agent = InProcessAgent()
    agent.ask("q1", "질문")
    assert run_log_of(agent)["timing_ms"] == {"plan": 1200, "tools": None, "compose": None, "validate": None}

    def fail(q, text):
        error = AnswerError("tool_error", "합성 실패", None, 6, trace=RULE_TRACE)
        error.llm_latency_ms = 800
        raise error

    monkeypatch.setattr(core_cli, "answer_run", fail)
    failing = InProcessAgent()
    with pytest.raises(AgentFailure):
        failing.ask("q1", "질문")
    assert run_log_of(failing)["timing_ms"]["plan"] == 800  # 답을 못 냈어도 LLM 에 쓴 시간은 남긴다


def test_in_process_agent_without_llm_has_no_timing(monkeypatch):
    # 규칙 기반만 썼으면(LLM 설정 없음) 계획 시간 칸을 두지 않는다
    import watt_ai.core.cli as core_cli

    run = SimpleNamespace(answer=RULE_ANSWER, trace=RULE_TRACE, llm_latency_ms=None)
    monkeypatch.setattr(core_cli, "answer_run", lambda q, text: run)
    agent = InProcessAgent()
    agent.ask("q1", "질문")
    assert "timing_ms" not in run_log_of(agent)


STAGES = {"tools": 15, "compose": 30, "validate": 4}


def test_stage_times_from_core_trace_fill_the_other_cells(monkeypatch, devcore):
    # core 추적 기록의 timing_ms 로 도구·응답·검증 칸을 채운다(LLM 경로·규칙 경로 모두)
    import watt_ai.core.cli as core_cli

    devcore["item"] = _item(status="answered", replans=0, answer=ANSWER, tool_errors=[], trace={"timing_ms": STAGES})
    agent = ExtAgent(settings=None, fallback=RuleAgent())
    agent.ask("q1", "질문")
    assert run_log_of(agent)["timing_ms"] == {"plan": 40, **STAGES}

    run = SimpleNamespace(answer=RULE_ANSWER, trace=RULE_TRACE | {"timing_ms": STAGES}, llm_latency_ms=None)
    monkeypatch.setattr(core_cli, "answer_run", lambda q, text: run)
    rules_only = InProcessAgent()
    rules_only.ask("q1", "질문")
    assert run_log_of(rules_only)["timing_ms"] == {"plan": None, **STAGES}  # LLM 없이도 나머지 칸은 있다


def test_fallback_replaces_stage_cells_with_rule_values(devcore):
    # 답을 만든 쪽(대체 경로)의 도구·응답·검증 시간을 쓰고, 계획 시간은 두 쪽을 더한다
    devcore["item"] = _item(error_code="tool_error", error="합성", trace={"timing_ms": {"tools": 99}})
    rule = RuleAgent()
    rule.run_log = {"timing_ms": {"plan": None, **STAGES}}
    agent = ExtAgent(settings=None, fallback=rule)
    agent.ask("q1", "질문")
    assert run_log_of(agent)["timing_ms"] == {"plan": 40, **STAGES}
