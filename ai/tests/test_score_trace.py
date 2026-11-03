"""Summary number tracing and source_ref scope checks (review aid for the evidence metric)."""

from __future__ import annotations

import pytest

from watt_ai.eval.score_trace import trace_summary

FIGURE = {"value": 100, "unit": "kWh", "period_start": "2025-01-01", "period_end": "2025-12-31", "source_ref": 0}
READABLE = "설비ID == 'BR-PV03' and 2025-01-01 <= 일자 <= 2025-12-31"


def _trace(summary: str, filter_text: str = READABLE, unit: str = "kWh") -> dict:
    answer = {"answer_summary": summary, "figures": [{**FIGURE, "unit": unit}], "evidence": [{"filter": filter_text}]}
    return trace_summary(answer)


@pytest.mark.parametrize(
    "summary",
    [
        "발전량은 2025 kWh입니다.",  # 질문의 연도와 같은 값을 계산값처럼 씀
        "발전량은 2025입니다.",
        "발전량은 2025 kWh보다 많습니다.",  # 비교 표현이 있어도 근거 조건에 없는 숫자다
    ],
)
def test_number_written_as_a_result_is_not_traced(summary: str):
    trace = _trace(summary)
    assert trace["untraced"] == ["2025"] and trace["auto_ok"] is False


def test_numbers_only_in_the_question_are_not_traced():
    # 명세 07 §6: figures·evidence로 추적돼야 한다. 질문에만 있는 숫자("1,000배", 비교 기준 연도)는 사람이 본다
    trace = _trace("원본의 1,000배 값은 단위 표기 문제이며 2024년 대비 발전량은 100 kWh입니다.")
    assert sorted(trace["untraced"]) == ["1,000", "2024년"]
    assert {"text": "100", "category": "figure"} in trace["traced"]


def test_facility_display_numbers_and_periods_are_traced():
    trace = _trace("보령 #3태양광의 2025년 발전량은 100 kWh입니다. #7태양광은 다루지 않고, 3 kWh 값은 근거가 없습니다.")
    assert {t["text"]: t["category"] for t in trace["traced"]} == {"3": "설비", "2025년": "기간", "100": "figure"}
    assert trace["untraced"] == ["7", "3"]  # 근거에 없는 설비 번호, '#' 없이 설비 번호와 같은 숫자


@pytest.mark.parametrize(
    ("summary", "traced"),
    [
        ("강수량 20mm 이상 온 날 발전량은 100 kWh입니다.", True),
        ("강수량 >= 20 조건에서 발전량은 100 kWh입니다.", True),
        ("강수량 20mm, 발전량 100 kWh입니다.", False),  # 비교 없이 조건 숫자만 씀
    ],
)
def test_filter_numbers_count_only_as_a_comparison(summary: str, traced: bool):
    trace = _trace(summary, filter_text="2025-01-01 <= 일자 <= 2025-12-31 and 강수량_mm >= 20")
    assert trace["auto_ok"] is traced
    assert ({"text": "20", "category": "조건"} in trace["traced"]) is traced


def test_number_with_a_figure_unit_needs_review():
    # 질문의 "15%"를 다시 썼더라도 figure도 %라서 계산값과 구분할 수 없다
    assert _trace("이용률은 15%입니다.", unit="%")["untraced"] == ["15"]


@pytest.mark.parametrize(
    ("figure", "filter_text", "expected"),
    [
        ({"facility_id": "BR-PV03"}, READABLE, "ok"),
        ({"period_start": "2024-12-15", "period_end": "2024-12-15"},
         "설비ID in [BR-PV01, BR-PV03] and 2024-01-01<=일자<=2024-12-31", "ok"),  # 순위의 하루 ⊂ 연간 후보 범위
        ({"facility_id": "BR-PV03"}, "설비ID in [BR-PV01, BR-PV03] and 2025-01-01<=일자<=2025-12-31", "ok"),
        ({"facility_id": "ALL"}, "2025-01-01 <= 일자 <= 2025-12-31", "ok"),  # 여러 설비 표기는 설비 검사 안 함
        ({"facility_id": "BR-PV01"}, READABLE, "mismatch"),
        ({"period_start": "2025-07-01", "period_end": "2025-07-31"},
         "설비ID == 'BR-PV03' and 2025-06-01 <= 일자 <= 2025-06-30", "mismatch"),
        ({"facility_id": "BR-PV01"}, "not (설비ID == 'BR-PV03') and 2025-01-01 <= 일자 <= 2025-12-31", "unverified"),
        ({}, "일자 inclusive range", "unverified"),  # 조건이 없는 문구
        ({"period_start": None, "period_end": None}, "일자 inclusive range", "ok"),  # 비교할 설비·기간이 없음
    ],
)  # fmt: skip
def test_figure_scope_is_checked_against_its_evidence(figure: dict, filter_text: str, expected: str):
    answer = {"answer_summary": "", "figures": [{**FIGURE, **figure}], "evidence": [{"filter": filter_text}]}
    trace = trace_summary(answer)
    got = "mismatch" if trace["ref_mismatch"] else "unverified" if trace["ref_unverified"] else "ok"
    assert got == expected and trace["auto_ok"] is (expected == "ok")


def test_merged_calls_without_source_ref_offset_are_caught():
    # 두 달을 따로 조회해 합칠 때 source_ref를 다시 매기지 않으면 7월 값이 6월 근거를 가리킨다(이주영 검토 M1)
    june = {**FIGURE, "period_start": "2025-06-01", "period_end": "2025-06-30", "source_ref": 0}
    july = {**FIGURE, "value": 120, "period_start": "2025-07-01", "period_end": "2025-07-31", "source_ref": 0}
    evidence = [
        {"filter": f"설비ID == 'BR-PV03' and 2025-{m}-01 <= 일자 <= 2025-{m}-{d}"} for m, d in (("06", 30), ("07", 31))
    ]
    trace = trace_summary({"answer_summary": "", "figures": [june, july], "evidence": evidence})
    assert [row["figure"] for row in trace["ref_mismatch"]] == [1] and trace["bad_source_refs"] == []
    fixed = trace_summary({"answer_summary": "", "figures": [june, {**july, "source_ref": 1}], "evidence": evidence})
    assert fixed["auto_ok"] is True


def test_unit_with_digit_is_not_a_number():
    assert _trace("합계는 100 MJ/m2입니다.", unit="MJ/m2")["untraced"] == []
    assert _trace("합계는 300 MJ/m2입니다.", unit="MJ/m2")["untraced"] == ["300"]
