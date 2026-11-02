"""LLM 계획 인자 검증(`core.planning.arg_check`) — 합성 설비 마스터·합성 질문만 쓴다."""

from __future__ import annotations

from datetime import date

import pytest

from watt_ai.core.hints import PeriodHint, build_aliases
from watt_ai.core.planning import PlannedCall
from watt_ai.core.planning.arg_check import (
    RULES,
    HintCheck,
    QuestionHints,
    check_calls,
    facility_not_covered,
    monthly_without_monthly_words,
    period_not_overlapping,
    read_hints,
)
from watt_data.query.selection import FacilityInfo

ROWS = [
    {"설비ID": "XA-PV01", "발전설비명_원본": "가람태양광#1", "사업현황_사업명": "가람 #1 태양광"},
    {"설비ID": "XA-PV02", "발전설비명_원본": "가람태양광#2", "사업현황_사업명": "가람 #2 태양광"},
    {"설비ID": "XB-PV01", "발전설비명_원본": "나래태양광", "사업현황_사업명": "나래 태양광"},
]
MASTER = (
    FacilityInfo("XA-PV01", "가람태양광#1", "가람 #1 태양광", "가람본부", "지상형"),
    FacilityInfo("XA-PV02", "가람태양광#2", "가람 #2 태양광", "가람본부", "수상형"),
    FacilityInfo("XB-PV01", "나래태양광", "나래 태양광", "나래본부", "지상형"),
)
ALIASES = build_aliases(ROWS)
MARCH = PeriodHint(date(2024, 3, 1), date(2024, 3, 31))


def gen(start="2024-03", end="2024-03", facilities=("XA-PV01",)) -> PlannedCall:
    args = {"start_date": start, "end_date": end}
    if facilities is not None:
        args["facility_ids"] = list(facilities)
    return PlannedCall("get_generation", args)


def smp(start="2024-03", end="2024-03") -> PlannedCall:
    return PlannedCall("get_smp", {"start_date": start, "end_date": end, "kind": "SMP_최대"})


def test_read_hints_uses_master_aliases_and_period_parser():
    hints = read_hints("가람 #2 태양광의 2024년 3월 발전량은?", ALIASES)
    assert hints.facility_ids == ("XA-PV02",)
    assert (hints.period.start, hints.period.end) == (MARCH.start, MARCH.end)


def test_wrong_facility_id_is_flagged_on_first_facility_call():
    hints = QuestionHints(("XA-PV02",), MARCH)
    issues = facility_not_covered(hints, [smp(), gen()], MASTER)
    assert list(issues) == [1]
    assert issues[1].code == "bad_arguments" and issues[1].field == "facility_ids"
    assert issues[1].valid == ("XA-PV02",) and "XA-PV02" in issues[1].message


def test_group_or_omitted_facilities_cover_named_facility():
    hints = QuestionHints(("XA-PV02",), MARCH)
    assert facility_not_covered(hints, [gen(facilities=["가람본부"])], MASTER) == {}
    assert facility_not_covered(hints, [gen(facilities=None)], MASTER) == {}
    assert facility_not_covered(hints, [gen(facilities=["XA-PV01"]), gen(facilities=["XA-PV02"])], MASTER) == {}


def test_facility_rule_skips_plans_without_facility_calls_or_hints():
    assert facility_not_covered(QuestionHints(("XA-PV02",), MARCH), [smp()], MASTER) == {}
    assert facility_not_covered(QuestionHints((), MARCH), [gen()], MASTER) == {}


def test_unknown_facility_name_is_left_to_registry():
    hints = QuestionHints(("XA-PV02",), MARCH)
    assert facility_not_covered(hints, [gen(facilities=["없는설비"])], MASTER) == {}


def test_period_far_from_question_is_flagged():
    hints = QuestionHints((), MARCH)
    issues = period_not_overlapping(hints, [gen("2023-03", "2023-03"), smp("2023-03", "2023-03")], MASTER)
    assert list(issues) == [0] and issues[0].field == "start_date" and "2024-03-01~2024-03-31" in issues[0].message


def test_one_overlapping_call_is_enough_for_relative_comparisons():
    hints = QuestionHints((), MARCH)  # "3월과 그 전달 비교" 같은 상대 기간: 2월 호출은 힌트 밖이어도 괜찮다
    assert period_not_overlapping(hints, [gen("2024-03", "2024-03"), gen("2024-02", "2024-02")], MASTER) == {}


def test_period_rule_skips_without_question_dates_or_dated_calls():
    assert period_not_overlapping(QuestionHints((), PeriodHint()), [gen("2023-03", "2023-03")], MASTER) == {}
    facilities = PlannedCall("list_facilities", {})
    assert period_not_overlapping(QuestionHints((), MARCH), [facilities], MASTER) == {}
    assert period_not_overlapping(QuestionHints((), MARCH), [gen("2024-13", "2024-13")], MASTER) == {}


def test_mixed_refuse_and_lookup_plan_is_not_flagged():
    hints = QuestionHints(("XA-PV02",), MARCH)
    refuse = PlannedCall("refuse", {"reason": "item_not_in_data"})
    assert check_calls(hints, [gen("2023-01", "2023-01"), refuse], MASTER) == {}


def test_check_calls_combines_rules_and_keeps_first_issue_per_call():
    hints = QuestionHints(("XA-PV02",), MARCH)
    issues = check_calls(hints, [gen("2023-03", "2023-03")], MASTER)
    assert list(issues) == [0] and issues[0].field == "facility_ids"
    assert check_calls(hints, [gen(facilities=["XA-PV02"])], MASTER) == {}


# --- 설비 범위(본부·전체) 안내 -------------------------------------------------------------------
HQ_ROWS = [
    {**row, "발전본부": hq} for row, hq in zip(ROWS, ("가람발전본부", "가람발전본부", "나래발전본부"), strict=True)
]
HQ_MASTER = tuple(
    FacilityInfo(f.facility_id, f.name, f.project_name, hq, f.install_type)
    for f, hq in zip(MASTER, ("가람발전본부", "가람발전본부", "나래발전본부"), strict=True)
)
HQ_ALIASES = build_aliases(HQ_ROWS)


def test_unresolvable_facility_name_gets_the_question_group_scope():
    hints = read_hints("가람발전본부 설비 2024년 3월 합계", HQ_ALIASES)
    issues = check_calls(hints, [gen(facilities=("가람발전본부 설비 두 곳",))], HQ_MASTER)
    assert issues[0].code == "bad_arguments" and "'가람발전본부'" in issues[0].message
    assert issues[0].valid == ("가람발전본부",)


def test_unresolvable_name_with_every_headquarters_says_omit():
    hints = read_hints("가람·나래 태양광 2024년 3월 합계", HQ_ALIASES)
    (error,) = check_calls(hints, [gen(facilities=("두 본부 전부",))], HQ_MASTER).values()
    assert "생략" in error.message


def test_group_name_argument_is_not_flagged():
    hints = read_hints("가람발전본부 설비 2024년 3월 합계", HQ_ALIASES)
    assert check_calls(hints, [gen(facilities=("가람발전본부",))], HQ_MASTER) == {}


def test_subset_of_the_group_is_flagged_as_not_covered():
    hints = read_hints("가람발전본부 설비 2024년 3월 합계", HQ_ALIASES)
    issues = check_calls(hints, [gen(facilities=("XA-PV02",))], HQ_MASTER)
    assert issues[0].valid == ("XA-PV01",)


# --- 힌트와 어긋난 refuse (DEC-20261101-02) ----------------------------------------------------------
REFUSE_ITEM = PlannedCall("refuse", {"reason": "item_not_in_data"})


def test_refuse_only_plan_for_answerable_question_is_flagged():
    hints = read_hints("가람 #1 태양광 2024년 3월 발전량 합계는?", ALIASES)
    issues = check_calls(hints, [REFUSE_ITEM], MASTER)
    assert issues[0].code == "bad_arguments" and issues[0].field == "reason"
    assert "2024-03-01~2024-03-31" in issues[0].message and "발전량" in issues[0].message
    assert "generation" not in issues[0].message


def test_period_reason_refuse_inside_supported_range_is_flagged():
    hints = read_hints("2025년 5월 SMP 평균 알려줘", ALIASES)
    plan = [PlannedCall("refuse", {"reason": "period_out_of_range"})]
    assert set(check_calls(hints, plan, MASTER)) == {0}


def test_refuse_is_kept_when_question_names_out_of_scope_item():
    hints = read_hints("가람 #1 태양광 2024년 3월 발전량과 REC 수익", ALIASES)
    assert check_calls(hints, [REFUSE_ITEM], MASTER) == {}


def test_refuse_is_kept_when_period_is_outside_supported_range():
    hints = read_hints("가람 #1 태양광 2019년 3월 발전량", ALIASES)
    assert check_calls(hints, [REFUSE_ITEM], MASTER) == {}


def test_refuse_is_kept_without_period_or_data_metric():
    assert check_calls(read_hints("가람 #1 태양광 발전량", ALIASES), [REFUSE_ITEM], MASTER) == {}
    assert check_calls(read_hints("2024년 3월 인버터 점검 기록", ALIASES), [REFUSE_ITEM], MASTER) == {}


def test_mixed_refuse_and_lookup_plan_is_not_checked():
    hints = read_hints("가람 #1 태양광 2024년 3월 발전량", ALIASES)
    assert check_calls(hints, [gen(facilities=("XB-PV01",)), REFUSE_ITEM], MASTER) == {}


@pytest.mark.parametrize(
    "question",
    [
        "2025년 8월 가람 #1 태양광의 패널 표면 온도는?",
        "2025년 8월 가람 #1 태양광의 풍력 발전량은?",
        "2025년 8월 제주 SMP는 얼마야?",
        "2025년 8월 가람 #1 태양광 발전량, 인버터 효율 같이 보여 줘",  # 혼합: 범위 밖 항목이 있으면 거부를 존중
        "2025년 8월 REC가격과 발전량",
    ],
)
def test_refuse_for_unsupported_item_vocabulary_is_respected(question):
    assert check_calls(read_hints(question, ALIASES), [REFUSE_ITEM], MASTER) == {}


def test_record_word_is_not_rec():
    hints = read_hints("가람 #1 태양광 2024년 3월 발전량 RECORD 기준", ALIASES)
    assert set(check_calls(hints, [REFUSE_ITEM], MASTER)) == {0}


# --- 월별 어휘 없이 월별 도구 (DEC-20261101-03 기각: 등록 해제, 규칙 함수만 직접 넘겨 확인) ----------------
MONTHLY_ONLY = (monthly_without_monthly_words,)


def test_monthly_rule_is_not_registered():
    assert monthly_without_monthly_words not in RULES
    hints = read_hints("가람 #1 태양광의 2024년 한 해 평균 이용률은?", ALIASES)
    assert check_calls(hints, [monthly()], MASTER) == {}


def monthly(start="2024-01", end="2024-12") -> PlannedCall:
    return PlannedCall(
        "get_monthly_series", {"metric": "이용률", "start_date": start, "end_date": end, "aggregation": "mean"}
    )


@pytest.mark.parametrize(
    "question",
    [
        "가람 #1 태양광의 2024년 한 해 평균 이용률은?",
        "2024년 상반기 가람 #1 태양광 이용률 평균",
        "2024년 3월 가람 #1 태양광 이용률",
    ],
)
def test_monthly_tool_without_monthly_words_is_flagged(question):
    (error,) = check_calls(read_hints(question, ALIASES), [monthly()], MASTER, MONTHLY_ONLY).values()
    assert error.code == "bad_arguments" and "get_capacity_factor" in error.message


@pytest.mark.parametrize(
    "question",
    [
        "가람 #1 태양광 2024년 월별 이용률 흐름",
        "가람 #1 태양광 2024년 이용률 추이",
        "가람 #1 태양광 2024년 최고 월과 최저 월",
        "2024년 이용률이 가장 컸던 달은?",
        "2024년 가을과 겨울의 가람 #1 태양광 이용률",
        "2024년 3월과 4월 가람 #1 태양광 이용률 비교",  # 달을 둘 이상 말함
    ],
)
def test_monthly_tool_with_monthly_intent_is_not_flagged(question):
    assert check_calls(read_hints(question, ALIASES), [monthly()], MASTER, MONTHLY_ONLY) == {}


def test_only_monthly_calls_are_flagged():
    hints = read_hints("가람 #1 태양광 2024년 3월 발전량과 이용률", ALIASES)
    calls = [gen("2024-03", "2024-03"), monthly("2024-03", "2024-03")]
    assert set(check_calls(hints, calls, MASTER, MONTHLY_ONLY)) == {1}


@pytest.mark.parametrize("item", ["패널 온도", "모듈 표면 온도", "인버터 온도", "인버터 가동률"])
def test_refuse_for_equipment_part_temperature_is_respected(item):
    """설비 부위 + 온도·가동률은 기온·이용률이 아니다(범위 밖 어휘)."""
    hints = read_hints(f"2025년 8월 가람 #1 태양광의 {item}는?", ALIASES)
    assert check_calls(hints, [REFUSE_ITEM], MASTER) == {}


def test_air_temperature_question_is_still_flagged():
    hints = read_hints("2025년 8월 가람 #1 태양광 지역의 평균 온도는?", ALIASES)
    assert set(check_calls(hints, [REFUSE_ITEM], MASTER)) == {0}


COUNT_ROWS = [
    {"설비ID": "XB-PV01", "발전설비명_원본": "나래1", "사업현황_사업명": "나래 #1 태양광", "발전본부": "나래본부"},
    {"설비ID": "XB-PV02", "발전설비명_원본": "나래2", "사업현황_사업명": "나래 #2 태양광", "발전본부": "나래본부"},
]
COUNT_MASTER = (
    FacilityInfo("XB-PV01", "나래1", "나래 #1 태양광", "나래본부", "지상형"),
    FacilityInfo("XB-PV02", "나래2", "나래 #2 태양광", "나래본부", "지상형"),
)
COUNT_QUESTION = "나래본부 태양광 2기의 2025년 발전량 합계"


def test_unresolved_name_with_count_gets_the_exact_ids():
    hints = read_hints(COUNT_QUESTION, build_aliases(COUNT_ROWS))
    assert hints.scope.counted and set(hints.facility_ids) == {"XB-PV01", "XB-PV02"}
    call = PlannedCall("get_generation", {"facility_ids": ["나래 2기"], "start_date": "2025-01", "end_date": "2025-12"})
    issue = check_calls(hints, (call,), COUNT_MASTER)[0]
    assert issue.code == "bad_arguments" and "XB-PV01" in issue.message and "XB-PV02" in issue.message


def test_one_of_counted_facilities_is_pointed_out():
    hints = read_hints(COUNT_QUESTION, build_aliases(COUNT_ROWS))
    call = PlannedCall("get_generation", {"facility_ids": ["XB-PV02"], "start_date": "2025-01", "end_date": "2025-12"})
    assert "XB-PV01" in check_calls(hints, (call,), COUNT_MASTER)[0].message


def test_missing_counted_ignores_calls_without_facilities():
    from types import SimpleNamespace

    frames = SimpleNamespace(master=COUNT_ROWS)
    check = HintCheck()
    assert check.missing_counted(COUNT_QUESTION, [("XB-PV02",), ()], frames) == ("XB-PV01",)
    assert check.missing_counted(COUNT_QUESTION, [("XB-PV01", "XB-PV02"), ()], frames) == ()
    assert check.missing_counted(COUNT_QUESTION, [(), ()], frames) == ()  # 설비 호출이 없으면 보지 않는다
    assert check.missing_counted("나래 태양광 발전량", [("XB-PV02",)], frames) == ()
