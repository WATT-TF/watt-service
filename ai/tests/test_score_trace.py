"""Summary number tracing: a number equal to one in the question is not traced by value alone."""

from __future__ import annotations

import pytest

from watt_ai.eval.score_trace import trace_summary

FIGURE = {"value": 100, "unit": "kWh", "period_start": "2025-01-01", "period_end": "2025-12-31", "source_ref": 0}


def _trace(summary: str, question: str, filter_text: str = "조건 없음", unit: str = "kWh") -> dict:
    answer = {"answer_summary": summary, "figures": [{**FIGURE, "unit": unit}], "evidence": [{"filter": filter_text}]}
    return trace_summary(answer, question)


@pytest.mark.parametrize(
    "summary",
    [
        "발전량은 2025 kWh입니다.",  # 질문의 연도와 같은 값을 계산값처럼 씀
        "발전량은 2025입니다.",
        "발전량은 2025 kWh보다 많습니다.",  # 비교 표현이 있어도 질문에서는 연도였다
    ],
)
def test_question_number_written_as_a_result_is_not_traced(summary: str):
    trace = _trace(summary, "2025년 발전량은?")
    assert trace["untraced"] == ["2025"] and trace["auto_ok"] is False


def test_restated_question_and_condition_numbers_are_traced():
    question = "보령 #3태양광의 2024년 대비 강수량 20mm 넘게 온 날 발전량은?"
    summary = "보령 #3태양광의 2025년 발전량은 2024년 대비 강수량 20mm 넘게 온 날 기준 100 kWh입니다."
    trace = _trace(summary, question)
    assert {t["text"]: t["category"] for t in trace["traced"]} == {
        "3": "질문", "2025년": "기간", "2024년": "질문", "20": "질문", "100": "figure",
    }  # fmt: skip
    assert trace["auto_ok"] is True


@pytest.mark.parametrize(
    ("summary", "traced"),
    [
        ("강수량 20mm 이상 온 날 발전량은 100 kWh입니다.", True),
        ("강수량 >= 20 조건에서 발전량은 100 kWh입니다.", True),
        ("강수량 20mm, 발전량 100 kWh입니다.", False),  # 비교 없이 조건 숫자만 씀
    ],
)
def test_filter_numbers_count_only_as_a_comparison(summary: str, traced: bool):
    trace = _trace(summary, "비 온 날 발전량은?", filter_text="02 강수량_mm >= 20")
    assert trace["auto_ok"] is traced
    assert ({"text": "20", "category": "조건"} in trace["traced"]) is traced


def test_question_number_with_a_figure_unit_needs_review():
    # 질문의 "15%"를 같은 단위로 다시 썼지만 figure도 %라서 계산값과 구분할 수 없다
    trace = _trace("이용률은 15%입니다.", "이용률 15%를 넘은 설비는?", unit="%")
    assert trace["untraced"] == ["15"]
