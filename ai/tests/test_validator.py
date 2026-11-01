"""검증기(`answers.validate_answer`·`trace`·`caveat_check`) — DEC-20261028-04 4절·합성 테스트 15번. 06 예시 3종은 회귀 확인용."""

from __future__ import annotations

import copy
import json

import pytest

from watt_ai.core.answers import validate_answer
from watt_ai.core.caveat_check import caveat_errors
from watt_ai.core.trace import TraceContext, facility_pattern, untraced_numbers
from watt_contracts import schema_path

EXAMPLES = schema_path().parent / "examples"
# 예시 요약이 인용하는 데이터 기간 경계(실사용에서는 `validation_context`가 Frames로 구한다)
BOUNDARY = TraceContext(boundary_dates=frozenset({"2024-03-06", "2024-03-07", "2026-08-31", "2026-09-01"}))


def load(name: str) -> dict:
    return json.loads((EXAMPLES / f"06_answer_example_{name}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["answered", "partial", "refused"])
def test_06_examples_pass(name):
    answer = load(name)
    checks = validate_answer(answer, BOUNDARY, answer["data_caveats"])
    assert checks["rule_errors"] == [], checks
    assert checks["schema_ok"] and checks["figures_traceable"] and checks["caveats_applied"]


def test_example_boundary_date_needs_the_boundary_context():
    """데이터 기간 경계는 호출자가 구해 넘긴 것만 인정한다. 없으면 요약의 경계 날짜는 추적 실패."""
    assert untraced_numbers(load("partial"))  # 2024년 3월 7일은 이 답의 figures·evidence에 없다
    assert untraced_numbers(load("partial"), BOUNDARY) == []


def test_calculation_value_needs_display_rounding_not_tolerance():
    answer = load("answered")
    answer["answer_summary"] = "총 발전량은 69,589.3 kWh입니다."  # 69589.248의 반올림은 69,589.2
    assert untraced_numbers(answer) == ["69,589.3"]
    answer["answer_summary"] = "총 발전량은 69,589.2 kWh입니다."
    assert untraced_numbers(answer) == []
    answer["answer_summary"] = "총 발전량은 약 8만 kWh입니다."  # 표시 자릿수 반올림 일치만 허용(±1% 아님)
    assert untraced_numbers(answer) == ["8만"]


def test_period_and_facility_numbers_trace_to_request_or_evidence_only():
    answer = load("answered")
    answer["answer_summary"] = "BR-PV04의 2025-09-15 값입니다."
    assert set(untraced_numbers(answer)) == {"BR-PV04", "2025-09-15"}
    context = TraceContext(request_dates=frozenset({"2025-09-15"}), request_facilities=frozenset({"BR-PV04"}))
    assert untraced_numbers(answer, context) == []


def test_alternative_period_must_be_data_period_metadata():
    answer = load("refused")
    answer["answer_summary"] = "2026-08-31까지 있고 2020-01-01에는 없습니다."
    assert untraced_numbers(answer, BOUNDARY) == ["2020-01-01"]


def test_zero_row_evidence_dates_are_traceable():
    answer = load("refused")
    answer["answer_summary"] = "2026-09-01 이후는 조회되지 않습니다."
    assert untraced_numbers(answer) == []


def test_question_only_numbers_are_not_traced():
    answer = load("answered")
    answer["answer_summary"] = "질문하신 777 kWh는 이 답에 없습니다."
    assert untraced_numbers(answer) == ["777"]


def test_threshold_is_traced_only_when_it_is_a_filter_comparison():
    answer = load("answered")
    answer["evidence"][0]["filter"] += " and 강수량_mm >= 20"
    answer["answer_summary"] = "기준은 20mm 이상입니다."
    assert untraced_numbers(answer) == []
    answer["answer_summary"] = "값 20이 있습니다."
    assert untraced_numbers(answer) == ["20"]


def test_source_ref_out_of_range_fails_traceability():
    answer = load("answered")
    answer["figures"][0]["source_ref"] = 5
    checks = validate_answer(answer)
    assert checks["figures_traceable"] is False and not checks["schema_ok"]


def test_untraced_summary_number_is_reported_in_rule_errors():
    answer = load("answered")
    answer["answer_summary"] += " 평균 1234.5 kWh."
    checks = validate_answer(answer)
    assert checks["figures_traceable"] is False
    assert any(e.startswith("summary_number_untraced:1234.5") for e in checks["rule_errors"])


def test_refused_may_carry_cause_caveats_and_zero_row_evidence():
    answer = load("refused")
    for caveats in (["OUT_OF_SCOPE"], ["SHORT_HISTORY_FACILITY"], ["NO_WEATHER_2026"], ["ZERO_OR_MISSING_DAYS"]):
        assert caveat_errors({**answer, "data_caveats": caveats}) == []


def test_refused_with_figures_or_value_caveat_is_rejected():
    answer = load("refused")
    assert "refused_with_figures" in caveat_errors({**answer, "figures": load("answered")["figures"]})
    assert caveat_errors({**answer, "data_caveats": ["UNIT_CORRECTED_2025H1"]}) == [
        "caveat_without_value:UNIT_CORRECTED_2025H1"
    ]


def test_out_of_scope_is_not_allowed_on_answered():
    assert caveat_errors({**load("answered"), "data_caveats": ["OUT_OF_SCOPE"]}) == ["out_of_scope_on_answered"]


def test_unknown_or_duplicate_caveat_is_rejected():
    answer = load("answered")
    assert caveat_errors({**answer, "data_caveats": ["NOPE"]}) == ["caveat_unknown:NOPE"]
    assert "caveats_duplicate" in caveat_errors({**answer, "data_caveats": ["NO_WEATHER_2026"] * 2})


def test_caveats_must_equal_judgement_when_given():
    answer = load("partial")
    assert caveat_errors(answer, ["NO_IRRADIANCE_BEFORE_2024_03"]) == []
    assert caveat_errors(answer, []) != []
    assert caveat_errors({**answer, "data_caveats": []}, ["NO_IRRADIANCE_BEFORE_2024_03"]) != []


def test_validation_does_not_mutate_input():
    answer = load("partial")
    before = copy.deepcopy(answer)
    validate_answer(answer, BOUNDARY)
    assert answer == before


def test_bare_day_is_a_count_not_a_date_tail():
    """지원 기간 경계(말일·1일)가 항상 인정돼도 단독 "N일"은 끝자리로 통과하지 않는다."""
    answer = load("answered")  # 기간 30일
    answer["answer_summary"] = "30일 합계이며 31일과 1일은 근거가 없습니다."
    assert untraced_numbers(answer, BOUNDARY) == ["31일", "1일"]


def test_bare_day_traces_to_a_day_count_figure():
    answer = load("answered")
    answer["figures"].append({**answer["figures"][0], "name": "일수", "value": 12, "unit": "일"})
    answer["answer_summary"] = "조건을 만족한 날은 12일입니다."
    assert untraced_numbers(answer) == []


def test_bare_month_does_not_pass_through_always_allowed_boundary():
    answer = load("answered")  # 이 답의 기간은 9월뿐, 경계에는 8월·3월이 있다
    answer["answer_summary"] = "9월 값이고 8월과 3월은 근거가 없습니다."
    assert untraced_numbers(answer, BOUNDARY) == ["8월", "3월"]


def test_korean_date_chain_is_compared_as_one_date():
    answer = load("refused")
    answer["answer_summary"] = "2026년 8월 31일까지 있습니다."
    assert untraced_numbers(answer, BOUNDARY) == []
    answer["answer_summary"] = "2026년 8월 15일까지 있습니다."  # 연·월·일 각각은 있어도 그 날짜는 없다
    assert untraced_numbers(answer, BOUNDARY) == ["2026년 8월 15일"]
    answer["answer_summary"] = "2026년 2월까지 있습니다."
    assert untraced_numbers(answer, BOUNDARY) == ["2026년 2월"]


def test_facility_id_is_not_limited_to_a_fixed_prefix():
    answer = load("answered")
    answer["answer_summary"] = "XY-ESS12 값입니다."  # 없는 설비: ID 통째로 보고, 12를 수치로 오인하지 않는다
    assert untraced_numbers(answer) == ["XY-ESS12"]
    context = TraceContext(request_facilities=frozenset({"XY-ESS12"}))
    assert untraced_numbers(answer, context) == []


def test_master_id_of_another_shape_is_read_as_a_facility():
    answer = load("answered")
    answer["answer_summary"] = "PV_77 값입니다."
    assert untraced_numbers(answer) == ["77"]  # 마스터를 모르면 숫자로 읽힌다
    context = TraceContext(known_facilities=frozenset({"PV_77"}), request_facilities=frozenset({"PV_77"}))
    assert untraced_numbers(answer, context) == []


def test_display_number_uses_trailing_digits_of_any_id():
    answer = load("answered")
    answer["evidence"][0]["filter"] = "설비ID == 'XY-ESS12' and 2025-09-01 <= 일자 <= 2025-09-30"
    answer["figures"][0]["facility_id"] = "XY-ESS12"
    answer["answer_summary"] = "#12 설비 값입니다."
    assert untraced_numbers(answer) == []


def test_longer_master_id_wins_over_its_prefix():
    assert facility_pattern({"PV_7", "PV_77"}).findall("PV_77") == ["PV_77"]


@pytest.mark.parametrize("text", ["8월", "31일", "2031년"])
def test_date_unit_number_does_not_pass_as_a_value_of_another_unit(text):
    answer = load("answered")
    answer["figures"][0]["value"] = float(text[:-1]) + 0.2
    answer["answer_summary"] = f"{text} 값입니다."
    assert untraced_numbers(answer) == [text]


def test_month_number_does_not_pass_as_a_day_count_or_filter_number():
    answer = load("answered")
    answer["figures"].append({**answer["figures"][0], "name": "일수", "value": 3, "unit": "일"})
    answer["evidence"][0]["filter"] += " and 강수량_mm >= 8"
    answer["answer_summary"] = "3월과 8월 이상입니다."
    assert untraced_numbers(answer) == ["3월", "8월"]


def test_month_day_without_year_does_not_pass_through_boundary():
    answer = load("answered")  # 이 답의 기간은 2025-09뿐, 경계에는 8월 31일이 있다
    answer["answer_summary"] = "8월 31일 값입니다."
    assert untraced_numbers(answer, BOUNDARY) == ["8월 31일"]
    answer["answer_summary"] = "9월 30일까지입니다."
    assert untraced_numbers(answer, BOUNDARY) == []
