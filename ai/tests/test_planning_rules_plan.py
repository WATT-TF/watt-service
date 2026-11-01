"""예비 경로 계획기(`planning.rules_plan`): 규칙 해석 결과 → 도구 호출. 합성 패러프레이즈·합성 CSV만 쓴다."""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from watt_ai.core.planning.rules import QueryPlan
from watt_ai.core.planning.rules_plan import RulesPlanner, to_calls
from watt_data.query import registry

SCHEMAS = {d["function"]["name"]: d["function"]["parameters"] for d in registry.declarations()}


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


def qp(metric, operation="value", grouping=None, facilities=("BR-PV01",), status="ready", reason=None, dates=True):
    start, end = ("2025-01-01", "2025-01-31") if dates else (None, None)
    return QueryPlan(None, tuple(facilities), start, end, metric, operation, grouping, None, False, status, reason)


@pytest.mark.parametrize(
    ("plan", "tool", "expected"),
    [
        (qp("generation", "sum"), "get_generation", {"facility_ids": ["BR-PV01"]}),
        (qp("generation", "average", "month"), "get_monthly_series", {"metric": "발전량", "aggregation": "mean"}),
        (qp("generation", "trend"), "get_monthly_series", {"aggregation": "sum"}),
        (qp("utilization"), "get_capacity_factor", {"facility_ids": ["BR-PV01"]}),
        (qp("settlement_estimate"), "get_settlement", {}),
        (qp("smp", facilities=()), "get_smp", {"kind": "주간평균"}),
        (qp("irradiance", facilities=()), "get_weather", {"metric": "일사량", "aggregation": "sum"}),
        (qp("temperature", facilities=()), "get_weather", {"metric": "평균기온", "aggregation": "mean"}),
        (qp("precipitation", "average", facilities=()), "get_weather", {"aggregation": "mean"}),
    ],
)
def test_metric_maps_to_one_declared_tool_with_valid_arguments(plan, tool, expected):
    (call,) = to_calls(plan)
    assert call.tool == tool
    assert {k: call.args[k] for k in expected} == expected
    assert call.args["start_date"] == "2025-01-01" and call.args["end_date"] == "2025-01-31"
    assert not list(Draft202012Validator(SCHEMAS[tool]).iter_errors(dict(call.args)))


def test_rank_with_one_named_facility_ranks_all_facilities():
    (call,) = to_calls(qp("generation", "rank"))
    assert "facility_ids" not in call.args


def test_missing_facility_means_all_facilities_for_facility_metrics():
    (call,) = to_calls(qp("generation", facilities=(), status="not_implemented", reason="missing_facility"))
    assert call.tool == "get_generation" and "facility_ids" not in call.args


@pytest.mark.parametrize(
    "plan",
    [
        qp("generation", grouping="week"),  # 주별 묶음 도구 없음
        qp("generation", dates=False),  # 기간을 못 읽음
        qp(None, status="not_implemented", reason="unsupported_metric"),
        qp("generation", status="not_implemented", reason="unsafe_instruction"),
    ],
)
def test_unsupported_shapes_give_an_empty_plan(plan):
    assert to_calls(plan) == ()


def test_out_of_scope_period_refuses_with_period_reason():
    plan = QueryPlan(None, (), "2030-01-01", "2030-01-31", "generation", status="out_of_scope")
    (call,) = to_calls(plan)
    assert (call.tool, dict(call.args)) == ("refuse", {"reason": "period_out_of_range"})


def test_out_of_scope_item_refuses_with_item_reason():
    plan = QueryPlan(None, (), "2025-01-01", "2025-01-31", None, status="out_of_scope")
    assert dict(to_calls(plan)[0].args) == {"reason": "item_not_in_data"}


def test_planner_reads_aliases_from_frames_master(tmp_path):
    planner = RulesPlanner.from_frames(fx.synthetic_frames(tmp_path, DAYS))
    plan = planner.plan("가나태양광의 2025년 1월 한 달 발전량 합계가 궁금합니다")
    assert plan.source == "rules"
    (call,) = plan.calls
    assert call.tool == "get_generation"
    assert dict(call.args) == {"start_date": "2025-01-01", "end_date": "2025-01-31", "facility_ids": ["BR-PV01"]}


def test_planner_ignores_feedback(tmp_path):
    planner = RulesPlanner.from_frames(fx.synthetic_frames(tmp_path, DAYS))
    question = "가나 태양광 2025년 1월 이용률 알려 줘"
    assert planner.plan(question) == planner.plan(question, ())


def test_smp_question_naming_another_kind_is_not_answered_with_weekly_average(tmp_path):
    planner = RulesPlanner.from_frames(fx.synthetic_frames(tmp_path, DAYS))
    assert planner.plan("2025년 1월 SMP 최대 값이 궁금해요").calls == ()
    assert planner.plan("2025년 1월 일가중 평균 SMP는?").calls == ()
    (call,) = planner.plan("2025년 1월 SMP 평균 알려줘").calls
    assert dict(call.args)["kind"] == "주간평균"


def test_weekly_average_smp_is_not_a_weekly_grouping(tmp_path):
    planner = RulesPlanner.from_frames(fx.synthetic_frames(tmp_path, DAYS))
    (call,) = planner.plan("2025년 1월 주간평균 SMP 알려줘").calls
    assert call.tool == "get_smp"


def qp_days(metric, start, end, **kw):
    return replace(qp(metric, **kw), date_start=start, date_end=end)


def test_season_grouping_becomes_monthly_values_without_season_boundaries():
    (call,) = to_calls(
        qp("utilization", "compare", "season", facilities=(), status="not_implemented", reason="missing_facility")
    )
    assert call.tool == "get_monthly_series" and call.args["metric"] == "이용률" and "facility_ids" not in call.args


def test_daily_grouping_of_one_day_is_that_day_value():
    (call,) = to_calls(qp_days("generation", "2025-01-10", "2025-01-10", operation="average", grouping="day"))
    assert (call.tool, call.args["start_date"], call.args["end_date"]) == ("get_generation", "2025-01-10", "2025-01-10")


def test_daily_grouping_up_to_31_days_lists_every_day():
    (call,) = to_calls(qp("generation", grouping="day"))
    assert call.tool == "get_daily_ranking" and call.args["n"] == 31 and call.args["metric"] == "발전량"
    assert not list(Draft202012Validator(SCHEMAS[call.tool]).iter_errors(dict(call.args)))
    assert to_calls(qp_days("generation", "2025-01-01", "2025-02-15", grouping="day")) == ()


def test_smp_daytime_word_is_not_a_weekly_grouping():
    (call,) = to_calls(qp("smp", grouping="week", facilities=()))
    assert call.tool == "get_smp" and call.args["kind"] == "주간평균"


def test_general_weather_queries_representative_items_and_named_facility_generation():
    calls = to_calls(qp("weather"))
    assert [c.tool for c in calls] == ["get_weather", "get_weather", "get_weather", "get_generation"]
    assert [c.args.get("metric") for c in calls[:3]] == ["일사량", "강수량", "평균기온"]
    assert [c.tool for c in to_calls(qp("weather", facilities=()))] == ["get_weather"] * 3


def test_group_names_pass_through_as_facility_arguments():
    plan = replace(qp("generation", "rank", facilities=()), groups=("보령발전본부",))
    (call,) = to_calls(plan)
    assert call.args["facility_ids"] == ["보령발전본부"]


def test_every_data_metric_in_the_question_gets_a_call(tmp_path):
    planner = RulesPlanner.from_frames(fx.synthetic_frames(tmp_path, DAYS))
    tools = [c.tool for c in planner.plan("가나태양광 2025년 1월 발전량과 같은 달 SMP 평균").calls]
    assert tools == ["get_generation", "get_smp"]


def test_same_call_from_two_metrics_is_kept_once(tmp_path):
    planner = RulesPlanner.from_frames(fx.synthetic_frames(tmp_path, DAYS))
    calls = planner.plan("2025년 1월 기상 조건과 일사량을 보여 줘").calls
    keys = [(c.tool, c.args.get("metric")) for c in calls]
    assert len(keys) == len(set(keys)) and ("get_weather", "일사량") in keys
