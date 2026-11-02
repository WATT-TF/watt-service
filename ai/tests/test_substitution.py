"""예비 경로 대체 판정(`core.substitution`): 규칙 호출이 오류 호출의 요청 부분을 전부 대신하는지. 합성 설비만 쓴다."""

from __future__ import annotations

from watt_ai.core.execution import ExecutedCall
from watt_ai.core.planning import PlannedCall
from watt_ai.core.substitution import substitute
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


def test_same_tool_covering_period_and_facilities_replaces():
    (got,) = substitute(
        [failed("get_generation", **gen(facility_ids=["AA-X01"]))], [rule("get_generation", **gen())], MASTER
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


def cond(**extra):
    return failed("get_conditional_summary", target_metric="발전량", aggregation="sum", **gen(), **extra)


def test_conditional_summary_with_unreadable_condition_is_replaced_by_period_tool_of_target():
    """조건 지표가 enum 밖이면 조건은 요청이 아니다 → 대상 지표의 기간 도구가 대신한다."""
    (got,) = substitute([cond(condition_metric="발전량")], [rule("get_generation", **gen())], MASTER)
    assert got.replaced and got.by == (0,)
    (got,) = substitute([cond(condition_metric="없는지표")], [rule("get_settlement", **gen())], MASTER)
    assert not got.replaced  # 다른 지표


def test_conditional_summary_with_readable_condition_needs_same_tool():
    (got,) = substitute([cond(condition_metric="일사량")], [rule("get_generation", **gen())], MASTER)
    assert not got.replaced


def test_unreadable_condition_not_replaced_by_ranking_or_series():
    for tool in ("get_daily_ranking", "get_monthly_series"):
        (got,) = substitute([cond(condition_metric="발전량")], [rule(tool, metric="발전량", **gen())], MASTER)
        assert not got.replaced


def test_unreadable_condition_still_needs_period_and_facility_cover():
    asked = cond(condition_metric="발전량")
    (got,) = substitute([asked], [rule("get_generation", **gen(end="2025-01-15"))], MASTER)
    assert not got.replaced
    (got,) = substitute([asked], [rule("get_generation", **gen(facility_ids=["AA-X01"]))], MASTER)
    assert not got.replaced


def test_unreadable_condition_replacement_needs_same_aggregation():
    """다른 도구가 대신하면 집계가 같아야 한다 — 합계 도구가 최댓값 요청을 대신하지 않는다."""
    (got,) = substitute([cond(condition_metric="발전량")], [rule("get_generation", **gen())], MASTER)
    assert got.replaced  # cond()는 sum
    asked = failed(
        "get_conditional_summary", target_metric="발전량", aggregation="max", condition_metric="발전량", **gen()
    )
    (got,) = substitute([asked], [rule("get_generation", **gen())], MASTER)
    assert not got.replaced
    weather = failed(
        "get_conditional_summary", target_metric="일사량", aggregation="max", condition_metric="x", **gen()
    )
    (got,) = substitute([weather], [rule("get_weather", metric="일사량", aggregation="max", **gen())], MASTER)
    assert got.replaced
    (got,) = substitute([weather], [rule("get_weather", metric="일사량", aggregation="sum", **gen())], MASTER)
    assert not got.replaced


def test_failed_rule_call_never_replaces():
    (got,) = substitute([failed("get_generation", **gen())], [rule("get_generation", ok=False, **gen())], MASTER)
    assert not got.replaced


def test_to_dict_is_trace_ready():
    (got,) = substitute([failed("get_generation", **gen())], [rule("get_generation", **gen())], MASTER)
    assert got.to_dict() == {"failed_index": 0, "tool": "get_generation", "error_code": "bad_arguments", "by": [0]}
