"""흐름의 예비 경로(DEC-20261027-03 "예비 경로 발동 조건")와 복합 질의 병합. 합성 CSV·가짜 계획기만 쓴다(LLM 없음)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from watt_ai.core.pipeline import MAX_PLANS, PipelineError, run
from watt_ai.core.planning import Plan, PlannedCall
from watt_ai.core.planning.llm import PlanUnavailable
from watt_ai.core.planning.rules_plan import RulesPlanner
from watt_contracts import schema_errors
from watt_data.query import registry
from watt_data.query.common import ToolError


def _fakes():
    path = Path(__file__).with_name("assembly_fakes.py")
    spec = importlib.util.spec_from_file_location("assembly_fakes", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("assembly_fakes", module)
    spec.loader.exec_module(module)
    return module


fx = _fakes()
DAYS = [f"2025-01-{d:02d}" for d in range(1, 32)] + [f"2025-02-{d:02d}" for d in range(1, 29)]
QUESTION = "가나태양광 2025년 1월 발전량 합계를 정리해 주세요"  # 합성 패러프레이즈


class FakeLLM:
    """시도마다 정해 둔 계획(호출 목록) 또는 `PlanUnavailable`을 낸다."""

    def __init__(self, *steps):
        self.steps, self.calls = list(steps), 0

    def plan(self, question, feedback=()):
        step = self.steps[self.calls]
        self.calls += 1
        if isinstance(step, Exception):
            raise step
        return Plan(tuple(step), "llm", "fake-model", "plan_vX")


class FixedRules:
    def __init__(self, calls):
        self.calls, self.asked = list(calls), 0

    def plan(self, question, feedback=()):
        self.asked += 1
        return Plan(tuple(self.calls), "rules")


def gen(start="2025-01", end="2025-01", **extra) -> PlannedCall:
    return PlannedCall("get_generation", {"start_date": start, "end_date": end, "facility_ids": ["BR-PV01"], **extra})


def cap(start="2025-01", end="2025-01") -> PlannedCall:
    return PlannedCall("get_capacity_factor", {"start_date": start, "end_date": end, "facility_ids": ["BR-PV01"]})


BAD_GEN = gen(aggregation="sum")  # get_generation에 없는 인자 → bad_arguments


@pytest.fixture
def frames(tmp_path):
    return fx.synthetic_frames(tmp_path, DAYS)


def test_composite_question_merges_figures_and_evidence_across_tools(frames):
    """발전량 + 이용률 두 도구: evidence는 호출 순서대로 이어지고 source_ref가 각 도구 근거를 가리킨다."""
    answer = run("C1", "합성 복합 질문", FakeLLM([gen(), cap()]), frames).answer
    assert schema_errors(answer) == [] and answer["status"] == "answered"
    files = [e["source_file"] for e in answer["evidence"]]
    assert len(files) >= 2
    first_len = len(registry.call("get_generation", dict(gen().args), frames).evidence)
    by_unit = {f["unit"]: f["source_ref"] for f in answer["figures"]}
    assert by_unit["kWh"] < first_len <= by_unit["%"] < len(answer["evidence"])
    assert answer["meta"]["model"] == "fake-model" and answer["meta"]["prompt_version"] == "plan_vX"


@pytest.mark.parametrize("reason", ["connection", "timeout", "bad_response"])
def test_llm_unavailable_goes_straight_to_rules(frames, reason):
    llm, rules = FakeLLM(PlanUnavailable(reason, "합성")), FixedRules([gen()])
    result = run("F1", QUESTION, llm, frames, fallback=rules)
    assert result.answer["status"] == "answered"
    assert result.fallback_reason == reason and result.replans == 0
    assert llm.calls == 1 and rules.asked == 1
    assert result.attempts[-1].plan.source == "rules" and result.answer["meta"]["model"] == "none"
    assert result.trace.to_dict()["plan_source"] == "rules"


def test_empty_llm_plan_goes_to_rules(frames):
    result = run("F2", QUESTION, FakeLLM([]), frames, fallback=FixedRules([gen()]))
    assert result.fallback_reason == "empty_plan" and result.answer["status"] == "answered"


def test_tool_error_after_replan_is_replaced_by_rules_and_traced(frames):
    llm = FakeLLM([BAD_GEN], [BAD_GEN])
    result = run("F3", QUESTION, llm, frames, fallback=FixedRules([gen("2025-01-01", "2025-01-31")]))
    assert llm.calls == MAX_PLANS and result.replans == 1
    assert result.fallback_reason == "tool_error" and result.answer["status"] == "answered"
    trace = result.trace.to_dict()
    assert trace["replacements"] == [
        {"failed_index": 0, "tool": "get_generation", "error_code": "bad_arguments", "by": [0]}
    ]
    assert [p["source"] for p in trace["plans"]] == ["llm", "llm", "rules"]
    assert trace["plans"][0]["calls"][0] == {
        "tool": "get_generation",
        "arguments": dict(BAD_GEN.args),
        "ok": False,
        "error_code": "bad_arguments",
        "error_message": "get_generation에 없는 인자: aggregation",
    }


def test_conditional_summary_with_vacuous_condition_is_replaced_by_period_tool(frames):
    """아무 날도 거르지 않는 조건으로 오류 → 규칙의 기간 도구가 대상 지표 요청을 전부 대신하면 answered(D07 계약 2절)."""
    bad = PlannedCall(
        "get_conditional_summary",
        {
            "target_metric": "발전량",
            "condition_metric": "발전량",
            "operator": ">",
            "threshold": -1,
            "aggregation": "sum",
            "start_date": "2025-01-01",
            "end_date": "2025-01-31",
            "facility_ids": ["BR-PV01"],
        },
    )
    llm = FakeLLM([bad], [bad])
    result = run("F3b", QUESTION, llm, frames, fallback=FixedRules([gen("2025-01-01", "2025-01-31")]))
    assert result.answer["status"] == "answered" and result.trace.to_dict()["replacements"][0]["by"] == [0]


def test_mistyped_real_condition_blocks_instead_of_answering_without_it(frames):
    """조건을 잘못 적은 호출을 조건 없는 합계로 대신해 answered를 내지 않는다(종료 코드 6 경로)."""
    bad = PlannedCall(
        "get_conditional_summary",
        {
            "target_metric": "발전량",
            "condition_metric": "일사",
            "operator": ">=",
            "threshold": 20,
            "aggregation": "sum",
            "start_date": "2025-01-01",
            "end_date": "2025-01-31",
            "facility_ids": ["BR-PV01"],
        },
    )
    with pytest.raises(PipelineError) as raised:
        run("F3c", QUESTION, FakeLLM([bad], [bad]), frames, fallback=FixedRules([gen("2025-01-01", "2025-01-31")]))
    assert raised.value.code == "tool_error"


def test_replan_correcting_a_mistyped_condition_value_answers(frames):
    """재계획이 잘못 적힌 조건 값만 바로잡으면 조건이 유지되므로 그 답을 쓴다."""
    args = {
        "target_metric": "발전량",
        "operator": ">=",
        "threshold": 20,
        "aggregation": "sum",
        "start_date": "2025-01-01",
        "end_date": "2025-01-31",
        "facility_ids": ["BR-PV01"],
    }
    bad = PlannedCall("get_conditional_summary", {**args, "condition_metric": "일사"})
    fixed = PlannedCall("get_conditional_summary", {**args, "condition_metric": "일사량"})
    result = run(
        "F3e", QUESTION, FakeLLM([bad], [fixed]), frames, fallback=FixedRules([gen("2025-01-01", "2025-01-31")])
    )
    assert result.answer["status"] != "refused" and result.trace.fallback_reason is None


def test_rules_plan_cannot_drop_a_successful_condition_call(frames):
    """조건 요약은 성공, 다른 호출만 오류 → 규칙 계획으로 바꾸면 조건이 사라지므로 차단한다."""
    done = PlannedCall(
        "get_conditional_summary",
        {
            "target_metric": "발전량",
            "condition_metric": "일사량",
            "operator": ">=",
            "threshold": 0,
            "aggregation": "sum",
            "start_date": "2025-01-01",
            "end_date": "2025-01-31",
            "facility_ids": ["BR-PV01"],
        },
    )
    rules = FixedRules([gen("2025-01-01", "2025-01-31")])
    with pytest.raises(PipelineError) as raised:
        run("F3d", QUESTION, FakeLLM([done, BAD_GEN], [done, BAD_GEN]), frames, fallback=rules)
    assert raised.value.code == "tool_error" and raised.value.trace.fallback_reason == "tool_error"


CONDITION_DONE = PlannedCall(
    "get_conditional_summary",
    {
        "target_metric": "발전량",
        "condition_metric": "일사량",
        "operator": ">=",
        "threshold": 0,
        "aggregation": "sum",
        "start_date": "2025-01-01",
        "end_date": "2025-01-31",
        "facility_ids": ["BR-PV01"],
    },
)


def test_rules_plan_cannot_drop_a_condition_from_an_earlier_attempt(frames):
    """첫 시도의 조건 호출을 재계획이 뺐어도 규칙 계획이 오류를 대신해 조건 없는 답을 내지 않는다."""
    rules = FixedRules([gen("2025-01-01", "2025-01-31")])
    with pytest.raises(PipelineError) as raised:
        run("F3e", QUESTION, FakeLLM([CONDITION_DONE, BAD_GEN], [BAD_GEN]), frames, fallback=rules)
    assert raised.value.code == "tool_error"


def test_flag_without_tool_error_does_not_block_rules_answer_for_condition(frames):
    """인자 검증 지적만 있으면 차단하지 않는다(도구 오류가 없다). 이 기준은 멘토 확인 대상이다."""
    flagged = gen("2025-01-01", "2025-01-31")
    check = lambda question, plan, frames: (
        {1: ToolError("bad_arguments", "합성 지적", "facility_ids")} if len(plan.calls) > 1 else {}
    )  # noqa: E731
    rules = FixedRules([gen("2025-01-01", "2025-01-31")])
    result = run("F3f", QUESTION, FakeLLM([CONDITION_DONE, flagged], []), frames, fallback=rules, check=check)
    assert result.answer["status"] == "answered" and result.attempts[-1].plan.source == "rules"


def test_replan_that_drops_a_failed_condition_goes_to_rules_and_blocks(frames):
    """재계획이 조건을 빼고 성공해도 앞 오류 호출을 대신하지 못하면 예비 경로 → 차단(D07 2절)."""
    bad = PlannedCall(
        "get_conditional_summary",
        {**CONDITION_DONE.args, "condition_metric": "일사"},
    )
    plain = gen("2025-01-01", "2025-01-31")
    with pytest.raises(PipelineError) as raised:
        run("F3g", QUESTION, FakeLLM([bad], [plain]), frames, fallback=FixedRules([plain]))
    assert raised.value.code == "tool_error"


def test_replan_that_fully_replaces_the_failed_call_answers_without_rules(frames):
    rules = FixedRules([gen("2025-01-01", "2025-01-31")])
    result = run("F3h", QUESTION, FakeLLM([BAD_GEN], [gen()]), frames, fallback=rules)
    assert result.answer["status"] == "answered" and rules.asked == 0


def test_rules_plan_cannot_drop_a_plain_successful_call(frames):
    smp = PlannedCall("get_smp", {"kind": "주간평균", "start_date": "2025-01-01", "end_date": "2025-01-31"})
    rules = FixedRules([gen("2025-01-01", "2025-01-31")])
    with pytest.raises(PipelineError) as raised:
        run("F3i", QUESTION, FakeLLM([smp, BAD_GEN], [smp, BAD_GEN]), frames, fallback=rules)
    assert raised.value.code == "tool_error"


def test_rules_plan_that_does_not_cover_the_failed_call_blocks(frames):
    """규칙 계획이 오류 호출(1~2월)을 1월만 대신하면 오류 호출을 남겨 차단한다 — answered로 숨기지 않는다."""
    bad = gen("2025-01", "2025-02", aggregation="sum")
    with pytest.raises(PipelineError) as caught:
        run("F4", QUESTION, FakeLLM([bad], [bad]), frames, fallback=FixedRules([gen()]))
    assert caught.value.code == "tool_error"
    assert caught.value.trace.replacements[0].by == ()
    assert caught.value.trace.fallback_reason == "tool_error"


def test_empty_rules_plan_after_tool_error_is_tool_error(frames):
    with pytest.raises(PipelineError) as caught:
        run("F5", QUESTION, FakeLLM([BAD_GEN], [BAD_GEN]), frames, fallback=FixedRules([]))
    assert caught.value.code == "tool_error"


def test_empty_rules_plan_without_failed_calls_is_no_calls(frames):
    with pytest.raises(PipelineError) as caught:
        run("F6", QUESTION, FakeLLM(PlanUnavailable("timeout", "합성")), frames, fallback=FixedRules([]))
    assert caught.value.code == "no_calls" and caught.value.trace.fallback_reason == "timeout"


def test_llm_failure_during_replan_keeps_the_first_tool_error(frames):
    """재계획 중 접속 실패: 앞 단계 오류가 남아 있으므로 빈 규칙 계획이면 no_calls가 아니라 tool_error다."""
    llm = FakeLLM([BAD_GEN], PlanUnavailable("connection", "합성"))
    with pytest.raises(PipelineError) as caught:
        run("F7", QUESTION, llm, frames, fallback=FixedRules([]))
    assert caught.value.code == "tool_error"


def test_rules_plan_with_its_own_tool_error_blocks(frames):
    with pytest.raises(PipelineError) as caught:
        run("F8", QUESTION, FakeLLM([]), frames, fallback=FixedRules([PlannedCall("없는_도구", {})]))
    assert caught.value.code == "tool_error"


def test_not_implemented_blocks_without_replan_or_fallback(frames):
    def runner(name, args, frames_):
        return (
            ToolError("not_implemented", "합성")
            if name == "get_capacity_factor"
            else registry.call(name, args, frames_)
        )

    llm, rules = FakeLLM([gen(), cap()], [gen()]), FixedRules([gen()])
    with pytest.raises(PipelineError) as caught:
        run("F9", QUESTION, llm, frames, fallback=rules, runner=runner)
    assert caught.value.code == "not_implemented"
    assert llm.calls == 1 and rules.asked == 0


def test_refuse_plan_does_not_trigger_fallback(frames):
    rules = FixedRules([gen()])
    result = run(
        "F10", QUESTION, FakeLLM([PlannedCall("refuse", {"reason": "item_not_in_data"})]), frames, fallback=rules
    )
    assert result.answer["status"] == "refused" and rules.asked == 0 and result.fallback_reason is None


def test_validation_failure_does_not_trigger_fallback(frames, monkeypatch):
    from watt_ai.core import finalize
    from watt_ai.core.summary import SummaryParts

    monkeypatch.setattr(finalize, "summary_parts", lambda *_: SummaryParts("합계는 9,999,999 kWh입니다."))
    rules = FixedRules([gen()])
    with pytest.raises(PipelineError) as caught:
        run("F11", QUESTION, FakeLLM([gen()]), frames, fallback=rules)
    assert caught.value.code == "not_traceable" and rules.asked == 0


def test_rules_fallback_used_once_from_real_interpreter(frames):
    """`RulesPlanner`(합성 마스터 별칭)로 대체 — 같은 도구·기간·설비라 대신한다."""
    llm = FakeLLM([BAD_GEN], [BAD_GEN])
    result = run("F12", QUESTION, llm, frames, fallback=RulesPlanner.from_frames(frames))
    assert result.answer["status"] == "answered" and result.trace.replacements[0].replaced
    assert sum(a.plan.source == "rules" for a in result.attempts) == 1


def test_flagged_refuse_gets_one_replan_and_a_second_refuse_stands(frames):
    """DEC-20261101-02: 힌트와 어긋난 첫 refuse는 재계획 1회, 재계획에서도 refuse면 그대로 refused."""
    from watt_ai.core.planning.arg_check import HintCheck

    question = "가나태양광 2025년 1월 발전량 합계를 알려 주세요"
    refuse = PlannedCall("refuse", {"reason": "item_not_in_data"})
    answered = run("F13", question, FakeLLM([refuse], [gen()]), frames, check=HintCheck())
    assert answered.answer["status"] == "answered" and answered.replans == 1
    assert answered.trace.to_dict()["plans"][0]["calls"][0]["error_code"] == "bad_arguments"
    refused = run("F14", question, FakeLLM([refuse], [refuse]), frames, check=HintCheck())
    assert refused.answer["status"] == "refused" and refused.replans == 1


def test_flagged_refuse_then_empty_replan_is_answered_by_rules(frames):
    """인자 검증 지적은 도구 오류가 아니다: 예비 경로가 대신하지 못해도 차단 사유로 남지 않는다."""
    from watt_ai.core.planning.arg_check import HintCheck

    question = "가나태양광 2025년 1월 발전량 합계를 알려 주세요"
    refuse = PlannedCall("refuse", {"reason": "item_not_in_data"})
    result = run("F15", question, FakeLLM([refuse], []), frames, fallback=FixedRules([gen()]), check=HintCheck())
    assert result.answer["status"] == "answered" and result.fallback_reason == "empty_plan"
    assert result.trace.replacements == ()


def test_real_tool_error_still_blocks_after_empty_replan(frames):
    with pytest.raises(PipelineError) as caught:
        run("F16", QUESTION, FakeLLM([BAD_GEN], []), frames, fallback=FixedRules([cap()]))
    assert caught.value.code == "tool_error"


@pytest.mark.parametrize("failure", [[], PlanUnavailable("timeout", "합성"), PlanUnavailable("empty_plan", "합성")])
def test_flagged_refuse_is_restored_when_replan_and_rules_give_nothing(frames, failure):
    """DEC-20261101-02 보완(어채은 검토 1번): 지적만으로 답 JSON 없이 끝나지 않는다 — 지적 전과 같은 refused."""
    from watt_ai.core.planning.arg_check import HintCheck

    question = "가나태양광 2025년 1월 발전량 합계를 알려 주세요"
    refuse = PlannedCall("refuse", {"reason": "item_not_in_data"})
    for fallback in (FixedRules([]), None):
        result = run("F17", question, FakeLLM([refuse], failure), frames, fallback=fallback, check=HintCheck())
        assert result.answer["status"] == "refused" and "OUT_OF_SCOPE" in result.answer["data_caveats"]
        assert result.attempts[-1].plan.calls == (refuse,)


def test_flagged_refuse_is_not_run_when_rules_answer(frames):
    """규칙 계획이 답하면 지적한 refuse를 실행하지 않는다 — 추적 로그에 LLM이 내지 않은 계획이 남지 않게."""
    from watt_ai.core.planning.arg_check import HintCheck

    question = "가나태양광 2025년 1월 발전량 합계를 알려 주세요"
    refuse = PlannedCall("refuse", {"reason": "item_not_in_data"})
    result = run("F18", question, FakeLLM([refuse], []), frames, fallback=FixedRules([gen()]), check=HintCheck())
    assert [a.plan.source for a in result.attempts] == ["llm", "rules"] and result.replans == 0


def test_trace_keeps_tool_error_message_and_success_has_none(frames):
    result = run("F9", QUESTION, FakeLLM([BAD_GEN], [gen()]), frames, fallback=FixedRules([gen()]))
    first, second = (p["calls"][0] for p in result.trace.to_dict()["plans"][:2])
    assert first["error_message"] == "get_generation에 없는 인자: aggregation"
    assert second["ok"] and second["error_message"] is None
