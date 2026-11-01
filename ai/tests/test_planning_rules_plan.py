"""예비 경로 계획기(`planning.rules_plan`): 규칙 해석 결과 → 도구 호출. 합성 패러프레이즈·합성 CSV만 쓴다."""

from __future__ import annotations

import importlib.util
import sys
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
        qp("generation", grouping="season"),  # 계절 경계는 데이터 계약에 없다
        qp("weather", facilities=()),  # 막연한 "기상"은 지표를 고를 수 없다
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
