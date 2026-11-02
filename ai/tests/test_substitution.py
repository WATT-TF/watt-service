"""예비 경로 대체 판정(`core.substitution`): 규칙 호출이 오류 호출의 요청 부분을 전부 대신하는지. 합성 설비만 쓴다."""

from __future__ import annotations

import pytest

from watt_ai.core.execution import ExecutedCall
from watt_ai.core.planning import PlannedCall
from watt_ai.core.substitution import drops_request, substitute
from watt_data.query.common import ToolError, ToolResult, Usage
from watt_data.query.selection import FacilityInfo

MASTER = (
    FacilityInfo("AA-X01", "가람태양광", "", "보령발전본부", "지상형"),
    FacilityInfo("AA-X02", "나래태양광", "", "보령발전본부", "수상형"),
)
OK = ToolResult("get_generation", (), (), Usage((), None, None, ()), "full")
ERR = ToolError("bad_arguments", "합성 오류", "start_date")


def failed(tool: str, **args) -> tuple[int, ExecutedCall]:
    return 0, ExecutedCall(PlannedCall(tool, args), ERR)


def rule(tool: str, ok: bool = True, **args) -> ExecutedCall:
    return ExecutedCall(PlannedCall(tool, args), OK if ok else ERR)


def gen(start="2025-01-01", end="2025-01-31", **extra):
    return {"start_date": start, "end_date": end, **extra}


def test_same_tool_same_period_and_facilities_replaces():
    (got,) = substitute(
        [failed("get_generation", **gen(facility_ids=["AA-X01"]))],
        [rule("get_generation", **gen(facility_ids=["AA-X01"]))],
        MASTER,
    )
    assert got.replaced and got.by == (0,) and got.error_code == "bad_arguments"


def test_other_tool_does_not_replace():
    (got,) = substitute([failed("get_generation", **gen())], [rule("get_settlement", **gen())], MASTER)
    assert not got.replaced


def test_shorter_period_does_not_replace():
    (got,) = substitute([failed("get_generation", **gen())], [rule("get_generation", **gen(end="2025-01-15"))], MASTER)
    assert not got.replaced


def test_fewer_facilities_do_not_replace():
    asked = failed("get_generation", **gen())  # 생략 = 전체 설비
    (got,) = substitute([asked], [rule("get_generation", **gen(facility_ids=["AA-X01"]))], MASTER)
    assert not got.replaced


def test_different_valid_metric_does_not_replace():
    asked = failed("get_weather", metric="일사량", aggregation="sum", **gen())
    (got,) = substitute([asked], [rule("get_weather", metric="강수량", aggregation="sum", **gen())], MASTER)
    assert not got.replaced


def test_invalid_argument_is_not_part_of_the_request():
    """오류의 원인인 잘못된 값(enum 밖 지표·읽을 수 없는 날짜·없는 설비)은 비교하지 않는다."""
    asked = failed("get_weather", metric="없는지표", aggregation="sum", start_date="2025-13", end_date="x")
    (got,) = substitute([asked], [rule("get_weather", metric="일사량", aggregation="sum", **gen())], MASTER)
    assert got.replaced
    asked = failed("get_generation", **gen(facility_ids=["없는설비"]))
    (got,) = substitute([asked], [rule("get_generation", **gen(facility_ids=["AA-X01"]))], MASTER)
    assert got.replaced


VACUOUS = {"condition_metric": "발전량", "operator": ">", "threshold": -1}


def cond(**extra):
    return failed("get_conditional_summary", target_metric="발전량", aggregation="sum", **gen(), **extra)


def test_conditional_summary_with_vacuous_condition_is_replaced_by_period_tool_of_target():
    """아무 날도 거르지 않는 조건은 요청이 아니다 → 대상 지표의 기간 도구가 대신한다."""
    (got,) = substitute([cond(**VACUOUS)], [rule("get_generation", **gen())], MASTER)
    assert got.replaced and got.by == (0,)
    (got,) = substitute([cond(**VACUOUS)], [rule("get_settlement", **gen())], MASTER)
    assert not got.replaced  # 다른 지표


def test_conditional_summary_with_readable_condition_needs_same_tool():
    (got,) = substitute([cond(condition_metric="일사량")], [rule("get_generation", **gen())], MASTER)
    assert not got.replaced


def test_vacuous_condition_not_replaced_by_ranking_or_series():
    for tool in ("get_daily_ranking", "get_monthly_series"):
        (got,) = substitute([cond(**VACUOUS)], [rule(tool, metric="발전량", **gen())], MASTER)
        assert not got.replaced


def test_vacuous_condition_still_needs_period_and_facility_cover():
    asked = cond(**VACUOUS)
    (got,) = substitute([asked], [rule("get_generation", **gen(end="2025-01-15"))], MASTER)
    assert not got.replaced
    (got,) = substitute([asked], [rule("get_generation", **gen(facility_ids=["AA-X01"]))], MASTER)
    assert not got.replaced


def test_vacuous_condition_replacement_needs_same_aggregation():
    """다른 도구가 대신하면 집계가 같아야 한다 — 합계 도구가 최댓값 요청을 대신하지 않는다."""
    (got,) = substitute([cond(**VACUOUS)], [rule("get_generation", **gen())], MASTER)
    assert got.replaced  # cond()는 sum
    asked = failed("get_conditional_summary", target_metric="발전량", aggregation="max", **VACUOUS, **gen())
    (got,) = substitute([asked], [rule("get_generation", **gen())], MASTER)
    assert not got.replaced
    weather = failed(
        "get_conditional_summary",
        target_metric="적설",
        aggregation="max",
        condition_metric="적설",
        operator=">=",
        threshold=-1,
        **gen(),
    )
    (got,) = substitute([weather], [rule("get_weather", metric="적설", aggregation="max", **gen())], MASTER)
    assert got.replaced
    (got,) = substitute([weather], [rule("get_weather", metric="적설", aggregation="sum", **gen())], MASTER)
    assert not got.replaced


@pytest.mark.parametrize(
    "condition",
    [
        {"condition_metric": "일사", "operator": ">=", "threshold": 20},  # 조건 지표 오타
        {"operator": ">", "threshold": 0},  # 조건 지표 누락
        {"condition_metric": "발전량", "operator": ">=", "threshold": 100},  # 자기 지표의 진짜 조건
        {"condition_metric": "발전량", "operator": "<", "threshold": -1},
        {"condition_metric": "발전량", "threshold": -1},  # 비교 연산 없음
        {"condition_metric": "이용률", "operator": ">", "threshold": -1},  # 다른 지표
    ],
)
def test_real_or_unreadable_condition_is_not_replaced_by_unconditioned_value(condition):
    (got,) = substitute([cond(**condition)], [rule("get_generation", **gen())], MASTER)
    assert not got.replaced


def test_same_tool_with_mistyped_condition_is_not_replaced_without_it():
    condition = {"condition_metric": "일사", "operator": ">=", "threshold": 20}
    asked = failed("get_daily_ranking", metric="발전량", **condition, **gen())
    (got,) = substitute([asked], [rule("get_daily_ranking", metric="발전량", **gen())], MASTER)
    assert not got.replaced
    fixed = {**condition, "condition_metric": "일사량"}
    (got,) = substitute([asked], [rule("get_daily_ranking", metric="발전량", **fixed, **gen())], MASTER)
    assert got.replaced


def conditional(**condition) -> ExecutedCall:
    return rule("get_conditional_summary", target_metric="발전량", aggregation="sum", **condition, **gen())


VALID = {"condition_metric": "일사량", "operator": ">=", "threshold": 20}


@pytest.mark.parametrize("wrong", [{"condition_metric": "일사"}, {"operator": "=>"}, {"threshold": "20도"}])
def test_call_correcting_a_mistyped_condition_value_replaces(wrong):
    (got,) = substitute([cond(**{**VALID, **wrong})], [conditional(**VALID)], MASTER)
    assert got.replaced


@pytest.mark.parametrize("changed", [{"operator": "<"}, {"threshold": 30}])
def test_valid_condition_values_must_stay_when_another_is_corrected(changed):
    asked = cond(**{**VALID, "condition_metric": "일사"})
    (got,) = substitute([asked], [conditional(**{**VALID, **changed})], MASTER)
    assert not got.replaced


@pytest.mark.parametrize(
    "given",
    [
        {**VALID, "condition_metric": "일사2"},  # 여전히 잘못된 값
        {"operator": ">=", "threshold": 20},  # 조건 지표를 뺌
    ],
)
def test_correction_needs_a_valid_value(given):
    (got,) = substitute([cond(**{**VALID, "condition_metric": "일사"})], [conditional(**given)], MASTER)
    assert not got.replaced


def test_other_tool_needs_valid_aggregation_and_the_same_period():
    bad_aggregation = failed("get_conditional_summary", target_metric="발전량", aggregation="평균", **VACUOUS, **gen())
    (got,) = substitute([bad_aggregation], [rule("get_generation", **gen())], MASTER)
    assert not got.replaced
    (got,) = substitute([cond(**VACUOUS)], [rule("get_generation", **gen(end="2025-02-28"))], MASTER)
    assert not got.replaced  # 넓은 기간의 합계는 요청 기간의 합계가 아니다
    (got,) = substitute([cond(**VACUOUS)], [rule("get_generation", **gen(start="2025-01", end="2025-01"))], MASTER)
    assert got.replaced


def test_drops_request_needs_every_earlier_call_continued():
    condition = {"condition_metric": "일사량", "operator": ">=", "threshold": 20}
    plain = PlannedCall("get_generation", gen())
    smp = PlannedCall("get_smp", {"kind": "주간평균", **gen()})
    done = ExecutedCall(PlannedCall("get_conditional_summary", {**condition, **gen()}), OK)
    assert drops_request([done], [plain], MASTER)
    assert drops_request([ExecutedCall(done.call, ERR)], [plain], MASTER)
    assert not drops_request([done], [done.call], MASTER)
    assert not drops_request([ExecutedCall(plain, OK)], [plain], MASTER)
    assert drops_request([ExecutedCall(smp, OK)], [plain], MASTER)  # 조건 없는 호출도 같다


def test_vacuous_smp_summary_is_continued_by_get_smp_regardless_of_aggregation():
    vacuous = {"condition_metric": "SMP", "operator": ">=", "threshold": -1, "target_metric": "SMP"}
    done = ExecutedCall(PlannedCall("get_conditional_summary", {**vacuous, "aggregation": "sum", **gen()}), OK)
    assert not drops_request([done], [PlannedCall("get_smp", {"kind": "주간평균", **gen()})], MASTER)
    assert drops_request([done], [PlannedCall("get_generation", gen())], MASTER)


def test_condition_on_metric_that_can_be_negative_is_a_real_condition():
    asked = failed(
        "get_conditional_summary",
        target_metric="평균기온",
        aggregation="sum",
        condition_metric="평균기온",
        operator=">",
        threshold=-1,
        **gen(),
    )
    (got,) = substitute([asked], [rule("get_weather", metric="평균기온", aggregation="sum", **gen())], MASTER)
    assert not got.replaced


def test_wider_period_or_facilities_do_not_replace_on_the_same_tool():
    (got,) = substitute([failed("get_generation", **gen())], [rule("get_generation", **gen(end="2025-02-28"))], MASTER)
    assert not got.replaced
    asked = failed("get_generation", **gen(facility_ids=["AA-X01"]))
    (got,) = substitute([asked], [rule("get_generation", **gen())], MASTER)
    assert not got.replaced


def test_failed_rule_call_never_replaces():
    (got,) = substitute([failed("get_generation", **gen())], [rule("get_generation", ok=False, **gen())], MASTER)
    assert not got.replaced


def test_to_dict_is_trace_ready():
    (got,) = substitute([failed("get_generation", **gen())], [rule("get_generation", **gen())], MASTER)
    assert got.to_dict() == {"failed_index": 0, "tool": "get_generation", "error_code": "bad_arguments", "by": [0]}
