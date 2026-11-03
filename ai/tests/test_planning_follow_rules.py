"""코드가 만드는 후속 호출(`planning.follow_rules`). 순위 값을 그대로 옮긴다."""

from __future__ import annotations

from watt_ai.core.planning import RankedCall, RankRow
from watt_ai.core.planning.follow_rules import can_follow, follow_calls

SPAN = {"start_date": "2099-01-01", "end_date": "2099-12-31"}
ROWS = (RankRow("2099-01-02", 9.123456789), RankRow("2099-01-03", 7.123456789))


def test_single_row_calls_metric_tool_on_that_day():
    rank = RankedCall({"metric": "SMP", **SPAN}, ROWS[:1])
    call = follow_calls([rank], ["추정정산액"], {"facility_ids": ["보령발전본부"]})[0]
    assert call.tool == "get_settlement"
    assert dict(call.args) == {"start_date": "2099-01-02", "end_date": "2099-01-02", "facility_ids": ["보령발전본부"]}


def test_many_rows_use_last_value_unrounded_as_threshold_with_order_operator():
    for order, operator in (("top", ">="), ("bottom", "<=")):
        call = follow_calls([RankedCall({"metric": "일사량", "order": order, **SPAN}, ROWS)], ["이용률"], {})[0]
        assert call.tool == "get_conditional_summary"
        assert call.args["threshold"] == 7.123456789 and call.args["operator"] == operator
        assert call.args["condition_metric"] == "일사량" and call.args["target_metric"] == "이용률"


def test_conditioned_rank_and_empty_rows_make_no_threshold_call():
    conditioned = RankedCall({"metric": "이용률", "condition_metric": "일사량", "operator": ">=", "threshold": 1}, ROWS)
    assert follow_calls([conditioned, RankedCall({"metric": "일사량"}, ())], ["발전량"], {}) == ()


def test_rank_facility_is_kept_when_question_gave_none():
    rank = RankedCall({"metric": "발전량", "facility_ids": ["BR-PV01"], **SPAN}, ROWS[:1])
    assert follow_calls([rank], ["이용률"], {})[0].args["facility_ids"] == ["BR-PV01"]


ONE = [RankedCall({"metric": "SMP", **SPAN}, ROWS[:1])]
MANY = [RankedCall({"metric": "일사량", **SPAN}, ROWS)]


def test_needs_words_linking_ranked_day_and_metric():
    assert can_follow("합성 지표가 가장 높은 날은 언제고 그날 값은?", ONE)
    assert can_follow("합성 지표 최고일의 값은?", ONE)
    assert not can_follow("1월 값 합과 합성 지표 최고일을 알려줘", ONE)


def test_unreadable_facility_scope_makes_no_call():
    for words in ("수상 설비", "가나 설비를 제외한", "가나 설비 빼고"):
        assert not can_follow(f"합성 지표 최고일의 {words} 값은?", ONE)


def test_many_rows_need_a_mean_question_only():
    assert can_follow("합성 지표 상위 5일의 값 평균은?", MANY)
    assert can_follow("합성 지표 상위 5일과 하위 5일의 값을 비교해줘", MANY)
    assert not can_follow("합성 지표 상위 5일의 값 합계는?", MANY)
    assert not can_follow("합성 지표 상위 5일의 값은?", MANY)


def test_date_elsewhere_in_question_is_not_a_link():
    assert not can_follow("최고 합성 지표와 4월 1일의 값은?", ONE)


def test_more_exclusion_and_aggregation_words_stop_the_call():
    assert not can_follow("합성 지표 최고일의 가나 뺀 설비 값은?", ONE)
    assert not can_follow("합성 지표 상위 5일의 평균 지표와 값 합은?", MANY)
