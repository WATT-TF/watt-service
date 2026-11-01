"""인자 정규화 규칙(norm_v1) 고정. 규칙을 바꾸면 normalize.VERSION을 올리고 이 테스트를 고친다."""

import pytest

from watt_ai.eval.plan_accuracy import normalize
from watt_ai.eval.plan_accuracy.types import PlannedCall as C


def gen(**args) -> C:
    return C("get_generation", {"start_date": "2024-03", "end_date": "2024-03", **args})


@pytest.fixture()
def same(pa_norm):
    return lambda a, b: pa_norm.key(a) == pa_norm.key(b)


def test_month_and_day_notation_are_equal(same):
    assert same(gen(), C("get_generation", {"start_date": "2024-03-01", "end_date": "2024-03-31"}))
    assert not same(gen(), C("get_generation", {"start_date": "2024-03-01", "end_date": "2024-03-30"}))


def test_facility_ids_ignore_order_duplicates_and_spelling(same, pa_hq):
    assert same(gen(facility_ids=["AA-X01", "BB-X01"]), gen(facility_ids=["BB-X01", "aa-x01", "AA-X01"]))
    assert same(gen(facility_ids=["AA-X01"]), gen(facility_ids=["가람 #1 태양광"]))
    assert same(gen(facility_ids=[pa_hq[0]]), gen(facility_ids=["AA-X02", "AA-X01"]))  # 본부 = 소속 설비 ID 집합


def test_omitted_or_empty_facility_ids_mean_all(same):
    assert same(gen(), gen(facility_ids=[]))
    assert same(gen(), gen(facility_ids=["AA-X01", "AA-X02", "BB-X01"]))


def test_install_type_selection_is_not_the_same_as_listing_ids(same):
    assert not same(gen(facility_ids=["수상형"]), gen(facility_ids=["AA-X02"]))


def test_declared_defaults_equal_omission(same):
    assert same(gen(), gen(value_basis="보정"))
    assert not same(gen(), gen(value_basis="원본"))


def test_numbers_compare_by_value(same):
    base = {"metric": "발전량", "start_date": "2024-03", "end_date": "2024-05"}
    cond = {"condition_metric": "강수량", "operator": ">=", "n": 3}
    assert same(
        C("get_daily_ranking", {**base, **cond, "threshold": 15}),
        C("get_daily_ranking", {**base, **cond, "threshold": 15.0}),
    )


def test_refuse_compares_reason_only(same):
    assert same(
        C("refuse", {"reason": "item_not_in_data", "requested": "가"}), C("refuse", {"reason": "item_not_in_data"})
    )
    assert not same(C("refuse", {"reason": "item_not_in_data"}), C("refuse", {"reason": "period_out_of_range"}))


def test_unresolvable_values_stay_raw_and_are_schema_errors(pa_norm, pa_hq):
    bad = gen(facility_ids=["없는설비"])
    assert pa_norm.key(bad) != pa_norm.key(gen())
    assert any("알 수 없는" in e for e in pa_norm.schema_errors(bad))
    assert pa_norm.schema_errors(C("get_generation", {"start_date": "2024-13", "end_date": "2024-13"}))
    assert pa_norm.schema_errors(C("no_such_tool", {})) == ["알 수 없는 도구 no_such_tool"]
    assert pa_norm.schema_errors(gen(facility_ids=[pa_hq[0]])) == []


@pytest.mark.parametrize("args", [{"start_date": "2024-03"}, {"start_date": 3, "end_date": "2024-03"}])
def test_malformed_arguments_are_schema_errors(pa_norm, args):
    assert pa_norm.schema_errors(C("get_generation", args))


def test_rules_are_recorded_with_a_version():
    assert normalize.VERSION == "norm_v1"
    assert len(normalize.RULES) == 7
