"""질문 지표·호출 대조(`planning.metric_cover`)와 인자 검증 규칙 `metric_not_called`."""

from __future__ import annotations

from watt_ai.core.hints import PeriodHint
from watt_ai.core.planning import PlannedCall
from watt_ai.core.planning.arg_check import QuestionHints, metric_not_called, rank_condition_partial
from watt_ai.core.planning.metric_cover import question_metrics, uncalled_metrics


def monthly(metric: str) -> PlannedCall:
    return PlannedCall("get_monthly_series", {"metric": metric, "start_date": "2099-01", "end_date": "2099-02"})


def test_reads_question_metrics():
    assert set(question_metrics("이용률과 SMP를 함께")) == {"utilization", "smp"}


def test_uncalled_keeps_only_metrics_no_call_covers():
    assert uncalled_metrics(("settlement_estimate", "smp"), [monthly("추정정산액")]) == ("SMP",)


def test_tool_metric_and_condition_args_count_as_covered():
    calls = [
        PlannedCall("get_settlement", {}),
        PlannedCall("get_conditional_summary", {"target_metric": "발전량", "condition_metric": "강수량"}),
    ]
    assert uncalled_metrics(("settlement_estimate", "generation", "precipitation"), calls) == ()


def test_efficiency_metric_covers_its_inputs():
    calls = [PlannedCall("get_capacity_factor", {"metric": "kwh_per_mj"})]
    assert uncalled_metrics(("utilization", "irradiance", "generation"), calls) == ()


def test_ambiguous_weather_items_are_not_checked():
    assert uncalled_metrics(("temperature", "sunshine"), [monthly("발전량")]) == ()


def test_vague_weather_word_needs_any_weather_item():
    assert uncalled_metrics(("weather",), [monthly("발전량")]) == ("일사량·강수량·평균기온",)
    assert uncalled_metrics(("weather",), [monthly("평균풍속")]) == ()
    assert uncalled_metrics(("weather",), [PlannedCall("get_weather", {})]) == ()


def _hints(*metrics: str) -> QuestionHints:
    return QuestionHints((), PeriodHint(None, None), metrics=metrics)


def test_rule_flags_first_call_and_names_missing_metric():
    issues = metric_not_called(_hints("generation", "smp"), [monthly("발전량")], [])
    assert list(issues) == [0] and issues[0].code == "bad_arguments" and "SMP" in issues[0].message


def test_rule_leaves_ranking_plans_to_follow_up_stage():
    rank = PlannedCall("get_daily_ranking", {"metric": "SMP"})
    assert metric_not_called(_hints("settlement_estimate", "smp"), [rank], []) == {}


def test_partial_rank_condition_is_flagged_and_complete_or_absent_is_not():
    partial = PlannedCall("get_daily_ranking", {"metric": "이용률", "condition_metric": "일사량"})
    full = PlannedCall(
        "get_daily_ranking", {"metric": "이용률", "condition_metric": "일사량", "operator": ">=", "threshold": 1}
    )
    plain = PlannedCall("get_daily_ranking", {"metric": "일사량"})
    issues = rank_condition_partial(_hints(), [plain, partial, full], [])
    assert list(issues) == [1] and "조건 인자를 빼고" in issues[1].message


def test_facility_particle_is_not_read_as_precipitation():
    assert "precipitation" not in question_metrics("이용률이 가장 낮은 설비가 어디야")
    assert "precipitation" in question_metrics("비가 온 날의 발전량")
