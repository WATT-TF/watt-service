"""LLM 계획 바로잡기(`planning.plan_repair`). 합성 설비·문장과 먼 연도만 쓴다."""

from __future__ import annotations

from watt_ai.core.hints import build_aliases
from watt_ai.core.planning import Plan, PlannedCall
from watt_ai.core.planning.plan_repair import PlanRepair

ROWS = [
    {
        "설비ID": f"XA-{i}",
        "사업현황_사업명": f"가람 #{i} 태양광",
        "발전설비명_원본": f"가람태양광#{i}",
        "발전본부": "가람발전본부",
    }
    for i in (1, 2)
] + [{"설비ID": "XB-1", "사업현황_사업명": "나래 태양광", "발전설비명_원본": "나래태양광", "발전본부": "나래발전본부"}]
REPAIR = PlanRepair(build_aliases(ROWS), frozenset({"XA-1", "XA-2", "XB-1"}))
YEAR = {"start_date": "2099-01", "end_date": "2099-12"}


def fixed(question, *calls, source="llm"):
    return REPAIR(question, Plan(tuple(calls), source)).calls


def tools(calls):
    return [c.tool for c in calls]


def gen(start, end, **extra):
    return PlannedCall("get_generation", {"start_date": start, "end_date": end, "facility_ids": ["XA-1"], **extra})


def rank(metric, **extra):
    return PlannedCall("get_daily_ranking", {"metric": metric, "n": 3, **YEAR, **extra})


def test_rules_plans_and_refuse_are_left_alone():
    refuse = PlannedCall("refuse", {"reason": "item_not_in_data"})
    assert fixed("2099년 3월과 5월 발전량 비교", gen("2099-03", "2099-05"), source="rules") == (
        gen("2099-03", "2099-05"),
    )
    assert fixed("2099년 3월과 5월 발전량 비교", refuse, gen("2099-03", "2099-05"))[0] == refuse


def test_facility_list_is_dropped_only_when_value_calls_exist():
    listing = PlannedCall("list_facilities", {})
    assert tools(fixed("2099년 3월 발전량", listing, gen("2099-03", "2099-03"))) == ["get_generation"]
    assert tools(fixed("설비 목록", listing)) == ["list_facilities"]


def test_merged_months_are_split():
    calls = fixed("2099년 3월과 5월 발전량 비교", gen("2099-03", "2099-05"))
    assert [c.args["start_date"] for c in calls] == ["2099-03", "2099-05"]


def test_missing_named_month_is_cloned():
    calls = fixed("2099년 3월 발전량, 2099년 5월 쪽과 견주면?", gen("2099-03", "2099-03", value_basis="보정"))
    assert [c.args["start_date"] for c in calls] == ["2099-03", "2099-05"]
    assert all(c.args["value_basis"] == "보정" for c in calls)


def test_month_range_and_day_are_not_split():
    span = gen("2099-03", "2099-05")
    assert fixed("2099년 3월부터 5월까지 발전량", span) == (span,)
    day = gen("2099-03-02", "2099-03-02")
    assert fixed("2099년 3월 2일 발전량", day) == (day,)


def test_monthly_series_covering_months_is_kept():
    call = PlannedCall("get_monthly_series", {"metric": "발전량", "start_date": "2099-03", "end_date": "2099-05"})
    assert fixed("2099년 3월과 5월 발전량 비교", call) == (call,)


def test_unasked_rank_becomes_monthly_and_keeps_asked_rank():
    calls = fixed("2099년 3월 발전량 부진 원인", rank("발전량", order="bottom"))
    assert tools(calls) == ["get_monthly_series"] and "n" not in calls[0].args
    asked = rank("발전량", order="bottom")
    assert fixed("2099년 발전량 하위 3일", asked) == (asked,)
    assert fixed("2099년 발전량 부진한 날 3일", asked) == (asked,)


def test_condition_without_threshold_ranks_on_condition_metric():
    call = rank("이용률", condition_metric="일사량")
    fixed_call = fixed("2099년 일사량 상위 3일의 이용률 평균", call)[0]
    assert fixed_call.args["metric"] == "일사량" and "condition_metric" not in fixed_call.args
    full = rank("이용률", condition_metric="일사량", operator=">=", threshold=1)
    assert fixed("2099년 일사량 10 넘는 날 이용률 상위 3일", full) == (full,)


def test_rank_subject_replaces_wrong_metric_only_when_clear():
    assert fixed("2099년 일사량 상위 3일의 이용률 평균", rank("이용률"))[0].args["metric"] == "일사량"
    assert fixed("2099년 이용률 상위 3일", rank("이용률"))[0].args["metric"] == "이용률"


def test_per_day_ranking_scope_is_judged_after_subject_fix():
    groups = {"facility_ids": ["XA-1", "XB-1"]}
    question = "가람·나래 2099년 일사량 상위 3일의 이용률 평균"
    assert "facility_ids" not in fixed(question, rank("일사량", **groups))[0].args
    # 대표 지표가 설비 값 지표로 바뀐 순위는 설비 범위를 그대로 둔다
    one = fixed("가람 #1 2099년 이용률 상위 3일", rank("일사량", facility_ids=["XA-1"]))[0]
    assert (one.args["metric"], one.args["facility_ids"]) == ("이용률", ["XA-1"])


def test_scope_counted_and_whole():
    call = PlannedCall("get_capacity_factor", YEAR)
    assert set(fixed("가람발전본부 2기 이용률", call)[0].args["facility_ids"]) == {"XA-1", "XA-2"}
    everyone = gen("2099-03", "2099-03", facility_ids=["XA-1", "XA-2", "XB-1"])
    assert "facility_ids" not in fixed("2099년 3월 발전량", everyone)[0].args
    named = gen("2099-03", "2099-03")
    assert fixed("가람 #1 2099년 3월 발전량", named) == (named,)


def test_part_of_whole_scope_is_widened():
    part = gen("2099-03", "2099-03", facility_ids=["XA-1", "XB-1"])
    assert "facility_ids" not in fixed("가람·나래 2099년 3월 발전량", part)[0].args


def test_missing_metric_added_with_same_period_and_tool():
    settle = PlannedCall("get_monthly_series", {"metric": "추정정산액", **YEAR})
    calls = fixed("2099년 정산액 정점인 시기를 발전량, SMP로 나눠 줘", settle)
    assert [c.args["metric"] for c in calls] == ["추정정산액", "발전량", "SMP"]
    assert {(c.args["start_date"], c.args["end_date"]) for c in calls} == {("2099-01", "2099-12")}


def test_vague_weather_word_adds_weather_for_each_period():
    calls = fixed("2099년 3월과 5월 발전량 격차, 기상으로 풀어 줘", gen("2099-03", "2099-05"))
    weather = [c for c in calls if c.tool == "get_weather"]
    assert len(weather) == 6 and {c.args["start_date"] for c in weather} == {"2099-03", "2099-05"}


def test_metric_on_ranked_day_is_left_to_follow_up():
    smp = PlannedCall("get_smp", {"kind": "주간평균", **YEAR})
    assert fixed("2099년 SMP 정점 시점과 그날 정산액 알려 줘", smp) == (smp,)


# rule-auditor 반례: 맞는 계획을 바꾸지 않는다


def test_added_facility_metric_follows_question_scope_or_is_skipped():
    smp = PlannedCall("get_smp", {"kind": "주간평균", "start_date": "2099-03", "end_date": "2099-03"})
    gen_call = fixed("가람 #1 2099년 3월 SMP와 발전량", smp)[-1]
    assert gen_call.tool == "get_generation" and gen_call.args["facility_ids"] == ["XA-1"]
    narrowed = gen("2099-03", "2099-03")
    assert tools(fixed("2099년 3월 발전량과 이용률", narrowed)) == ["get_generation"]


def test_detail_metrics_are_not_overwritten_by_rank_subject():
    eff = rank("kwh_per_mj")
    assert fixed("2099년 발전 효율 상위 5일", eff) == (eff,)
    hot = rank("최고기온")
    assert fixed("2099년 최고기온 상위 3일", hot) == (hot,)


def test_ranges_exclusions_and_partial_months_are_not_split():
    for question in ("2099년 1월-3월 발전량 합계", "2099년 1월에서 3월 발전량", "2099년 발전량, 2월·3월 제외"):
        call = gen("2099-01", "2099-12")
        assert fixed(question, call) == (call,), question
    early = gen("2099-03-01", "2099-03-10")
    assert fixed("2099년 3월과 5월 상순 비교", early)[0] == early


def test_different_metrics_are_not_multiplied_over_months():
    calls = (
        gen("2099-03", "2099-03"),
        PlannedCall("get_smp", {"kind": "주간평균", "start_date": "2099-05", "end_date": "2099-05"}),
    )
    assert fixed("2099년 3월 발전량과 5월 SMP", *calls) == calls


def test_day_words_keep_daily_rank():
    daily = rank("발전량", n=31)
    for question in ("2099년 3월 일별 발전량", "2099년 SMP 최댓값은 언제?"):
        assert fixed(question, daily) == (daily,), question


def test_whole_scope_is_not_widened_over_named_facility_or_per_facility():
    one = gen("2099-03", "2099-03")
    assert fixed("가람·나래 중 가람 #1 2099년 3월 발전량", one) == (one,)
    assert fixed("가람·나래 설비별 2099년 3월 발전량", one) == (one,)


def test_given_threshold_keeps_condition_for_replan():
    call = rank("이용률", condition_metric="강수량")
    assert fixed("2099년 강수량 20mm 넘는 날 이용률 상위 3일", call) == (call,)


def test_other_smp_kind_and_mean_word_are_respected():
    gen_call = PlannedCall("get_monthly_series", {"metric": "발전량", **YEAR})
    assert tools(fixed("2099년 발전량과 일가중평균 SMP", gen_call)) == ["get_monthly_series"]
    period = gen("2099-03", "2099-03", facility_ids=None)
    weather = [c for c in fixed("2099년 3월 발전량과 평균 일사량", period) if c.tool == "get_weather"]
    assert weather and weather[0].args["aggregation"] == "mean"


def test_words_like_from_data_do_not_hide_named_months():
    calls = fixed("원본 자료에서 2099년 3월 발전량이 2099년 5월 쪽과 다른가?", gen("2099-03", "2099-03"))
    assert [c.args["start_date"] for c in calls] == ["2099-03", "2099-05"]


def test_exclusion_is_neither_widened_nor_used_for_added_metrics():
    part = gen("2099-03", "2099-03", facility_ids=["XA-2", "XB-1"])
    assert fixed("가람·나래에서 가람 #1 빼고 2099년 3월 발전량", part) == (part,)
    weather = PlannedCall(
        "get_weather", {"metric": "일사량", "aggregation": "sum", "start_date": "2099-03", "end_date": "2099-03"}
    )
    assert tools(fixed("가람 #1 제외한 2099년 3월 발전량과 일사량", weather)) == ["get_weather"]


def test_sum_question_over_named_months_is_not_split():
    call = gen("2099-01", "2099-02")
    assert fixed("2099년 1월과 2월 발전량 합계", call) == (call,)


def test_threshold_words_without_number_keep_condition():
    call = rank("발전량", condition_metric="일사량")
    assert fixed("2099년 일사량이 평균을 넘은 날 중 발전량 상위 3일", call) == (call,)


def test_mean_applies_only_to_the_weather_item_it_is_next_to():
    period = gen("2099-03", "2099-03", facility_ids=None)
    weather = [c for c in fixed("2099년 3월 일평균 발전량과 강수량", period) if c.tool == "get_weather"]
    assert weather and weather[0].args["aggregation"] == "sum"
