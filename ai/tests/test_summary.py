"""템플릿 요약(`core.summary`): status별 문장 구성, 요약 숫자 ⊂ figures. 합성 CSV와 고정 계획기만 쓴다(LLM 없음)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from watt_ai.core.assembly import Assembled
from watt_ai.core.execution import ExecutedCall
from watt_ai.core.pipeline import run
from watt_ai.core.planning import Plan, PlannedCall
from watt_ai.core.summary import MAX_SUMMARY_CHARS, summarize
from watt_ai.core.trace import untraced_numbers
from watt_contracts import schema_errors
from watt_data.query.common import ToolResult, Usage
from watt_data.query.frames import Frames
from watt_data.query.judgement import CallJudgement, Judgement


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


class Scripted:
    def __init__(self, *calls: PlannedCall) -> None:
        self.calls = calls

    def plan(self, question, feedback=()):
        return Plan(self.calls, "rules")


def gen(start: str, end: str) -> PlannedCall:
    return PlannedCall("get_generation", {"start_date": start, "end_date": end, "facility_ids": ["BR-PV01"]})


def answer_of(frames, *calls: PlannedCall) -> dict:
    return run("Q", "합성 질문", Scripted(*calls), frames).answer


def figure(name="기간 합계", value=1234.56, unit="kWh", formula="sum(발전량_kWh)", facility="BR-PV01") -> dict:
    return {
        "name": name,
        "value": value,
        "unit": unit,
        "formula": formula,
        "facility_id": facility,
        "period_start": "2025-01-01",
        "period_end": "2025-01-31",
        "source_ref": 0,
    }


def summary_of(status, figures=(), caveats=(), calls=(), notes=()) -> str:
    usage = Usage((), None, None, ())  # 지표를 정하지 않은 호출: 문장에 지표 이름이 붙지 않는다
    item = ExecutedCall(PlannedCall("x", {}), ToolResult("x", (), (fx.evidence(),), usage, "full", notes=tuple(notes)))
    judged = Judgement(status, tuple(caveats), tuple(calls), 0)
    return summarize(Assembled(status, tuple(figures), (), tuple(caveats)), (item,), judged, None)


def judged_call(outcome: str, reasons: tuple[str, ...], *caveats: str) -> CallJudgement:
    return CallJudgement(0, "x", outcome, reasons, caveats)


@pytest.fixture
def frames(tmp_path):
    return fx.synthetic_frames(tmp_path, DAYS)


@pytest.fixture
def rainy_frames(tmp_path):
    """앞 10일은 강수량 25mm, 나머지는 0mm인 합성 기상."""
    fx.synthetic_frames(tmp_path, DAYS)
    rows = [f"X,{day},{25 if index < 10 else 0}" for index, day in enumerate(DAYS)]
    (tmp_path / fx.WEATHER_FILE).write_text("﻿" + "\n".join(("ASOS지점,일자,강수량_mm", *rows)) + "\n", encoding="utf-8")
    return Frames({path.name[:2]: path for path in tmp_path.glob("*.csv")})


def test_answered_cites_period_facility_and_rounded_figure():
    text = summary_of("answered", [figure()])
    assert text.startswith("2025년 1월 BR-PV01 기간 합계 1,234.6 kWh입니다. ")
    assert "산식: sum(발전량_kWh)" in text


def test_limit_sentence_is_omitted_without_caveats():
    assert "데이터 한계" not in summary_of("answered", [figure()])
    assert "추정치" in summary_of("answered", [figure()], ["ESTIMATED_SETTLEMENT"])


def test_formula_with_digits_is_not_quoted():
    text = summary_of("answered", [figure(formula="sum(값 where 강수 >= 20)")])
    assert ">=" not in text and "근거 항목 참고" in text


def test_shared_scope_is_written_once():
    text = summary_of("answered", [figure(), figure(name="일 평균", value=39.8)])
    assert text.count("2025년 1월") == 1 and text.count("BR-PV01") == 1


def test_name_repeating_facility_or_date_is_dropped():
    assert "BR-PV01 BR-PV01" not in summary_of("answered", [figure(name="BR-PV01"), figure(name="X", facility=None)])
    assert "2025-01" not in summary_of("answered", [figure(name="2025-01")])


def test_figure_gets_metric_of_the_call_that_made_it(frames):
    summary = answer_of(frames, gen("2025-01", "2025-01"))["answer_summary"]
    assert summary.startswith("2025년 1월 BR-PV01 발전량 ")


def test_many_figures_keep_both_ends_within_schema_length():
    many = [figure(name=f"항목{chr(0xAC00 + i)}", value=i * 1000.5) for i in range(200)]
    many[-1] = figure(name="최고 월", value=7.5)
    text = summary_of("answered", many, ["UNIT_CORRECTED_2025H1", "ZERO_OR_MISSING_DAYS", "ESTIMATED_SETTLEMENT"])
    assert "나머지는 수치 항목" in text and len(text) <= MAX_SUMMARY_CHARS
    assert "항목가" in text and "최고 월 7.5 kWh" in text


def test_long_derived_name_drops_detail_so_its_value_stays():
    span = "2025-01-01~2025-01-31 " + "·".join(f"AA-PV{i:02d}" for i in range(8))
    derived = figure(name=f"기간 합계 비율({span} ÷ {span})", value=2.5, unit="배", facility=None)
    many = [figure(name=f"항목{chr(0xAC00 + i)}", value=i * 1000.5) for i in range(40)]
    text = summary_of("answered", [*many, derived], ["UNIT_CORRECTED_2025H1"])
    assert "기간 합계 비율 2.5배" in text and "÷" not in text and len(text) <= MAX_SUMMARY_CHARS


def test_short_derived_name_keeps_its_direction():
    text = summary_of("answered", [figure(name="비율(A ÷ B)", value=2.5, unit="배", facility=None)])
    assert "비율(A ÷ B) 2.5배" in text


def test_tool_note_reaches_answer_without_figures():
    text = summary_of("answered", notes=["요청 기간에 적설 기록이 없다"])
    assert "적설 기록이 없다" in text and len(text.split(". ")) == 2


def test_partial_reason_uses_only_the_unmet_call():
    caveats = ["UNIT_CORRECTED_2025H1", "ZERO_OR_MISSING_DAYS", "OUT_OF_SCOPE"]
    calls = [
        judged_call("answered", (), "UNIT_CORRECTED_2025H1", "ZERO_OR_MISSING_DAYS"),
        judged_call("unanswered", ("item_not_in_data",), "OUT_OF_SCOPE"),
    ]
    text = summary_of("partial", [figure()], caveats, calls)
    gap, limit = text.split("제공하지 못한 부분의 사유: ")[1].split(" 데이터 한계: ")
    assert "범위 밖" in gap and "빠진 날" not in gap
    assert "빠진 날" in limit and "보정값" in limit


def test_partial_reason_skips_unrelated_caveat_of_the_same_call():
    caveats = ["SHORT_HISTORY_FACILITY", "OUT_OF_SCOPE"]
    calls = [judged_call("partial", ("period_clipped",), *caveats)]
    gap, limit = summary_of("partial", [figure()], caveats, calls).split("사유: ")[1].split(" 데이터 한계: ")
    assert "범위 밖" in gap and "짧은" not in gap and "짧은" in limit


def test_partial_missing_rows_reason_names_missing_days():
    calls = [judged_call("partial", ("named_facility_no_data",), "ZERO_OR_MISSING_DAYS")]
    assert "사유: 발전량이 영이거나 빠진 날" in summary_of("partial", [figure()], ["ZERO_OR_MISSING_DAYS"], calls)


def test_partial_without_gap_caveat_uses_default_sentence():
    assert "나머지는 제공 데이터에서 계산하지" in summary_of("partial", [figure()])


def test_period_outside_data_refusal_suggests_common_period(frames):
    answer = answer_of(frames, gen("2031-01", "2031-01"))
    assert answer["status"] == "refused"
    assert "기간 밖" in answer["answer_summary"]
    assert "2023년 11월 1일부터 2026년 8월 31일까지" in answer["answer_summary"]
    assert "범위 밖의 요청" not in answer["answer_summary"]  # 사유 문장이 이미 말한다
    assert schema_errors(answer) == []


def test_item_refusal_lists_only_provided_items_without_numbers(frames):
    answer = answer_of(frames, PlannedCall("refuse", {"reason": "item_not_in_data", "requested": "요청원문9"}))
    summary = answer["answer_summary"]
    assert answer["status"] == "refused" and "항목을 조회할 수 있습니다" in summary and "발전량" in summary
    assert not any(c.isdigit() for c in summary)


def test_answer_from_pipeline_has_only_traced_numbers(frames):
    answer = answer_of(frames, gen("2025-01", "2025-01"))
    assert answer["status"] == "answered" and any(c.isdigit() for c in answer["answer_summary"])
    assert answer["validation"]["figures_traceable"] is True
    assert untraced_numbers(answer) == []


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("get_conditional_summary", {"target_metric": "발전량", "aggregation": "sum"}),
        ("get_daily_ranking", {"metric": "발전량", "n": 2}),
    ],
)
def test_condition_call_names_target_metric_and_traces_threshold(rainy_frames, tool, args):
    condition = {"condition_metric": "강수량", "operator": ">=", "threshold": 20}
    period = {"start_date": "2025-01", "end_date": "2025-01", "facility_ids": ["BR-PV01"]}
    answer = answer_of(rainy_frames, PlannedCall(tool, {**args, **condition, **period}))
    summary = answer["answer_summary"]
    assert answer["status"] == "answered" and "발전량" in summary and "조건: 강수량 >= 20" in summary
    assert answer["validation"]["figures_traceable"] is True and schema_errors(answer) == []


def test_invented_number_in_summary_would_be_caught(frames):
    answer = answer_of(frames, gen("2025-01", "2025-01"))
    answer["answer_summary"] += " 추가로 987,654.3 kWh입니다."
    assert untraced_numbers(answer) == ["987,654.3"]


def test_unit_with_digit_is_not_a_number():
    answer = {"answer_summary": "합계 1.5 MJ/m2입니다.", "figures": [figure(value=1.5, unit="MJ/m2")], "evidence": []}
    assert untraced_numbers(answer) == []


def test_wrong_value_with_digit_unit_is_caught():
    answer = {"answer_summary": "합계 3 MJ/m2입니다.", "figures": [figure(value=1.5, unit="MJ/m2")], "evidence": []}
    assert untraced_numbers(answer) == ["3"]


def _overflowing(supporting):
    """넘치는 요약: 기간 전체 값 1개 + 설비 내역 줄 + 해석 근거(기상) 줄."""
    gen_call = ExecutedCall(PlannedCall("get_generation", {}), fx.result([], used=("BR-PV01",)))
    wx_call = ExecutedCall(
        PlannedCall("get_weather", {}), fx.result([], used=(), facility_tool=False, tool="get_weather")
    )
    rows = [figure("기간 합계", 9876.5, facility=None)]
    rows += [figure(f"XQ-{i:02d}", 100.0 + i, facility=f"XQ-{i:02d}") for i in range(40)]
    rows += [{**figure("평균", 21.5, "°C", facility=None), "source_ref": 1}]
    judged = Judgement("answered", (), (), 0)
    return summarize(Assembled("answered", tuple(rows), (), ()), (gen_call, wx_call), judged, None, (), supporting)


def test_overflow_defers_breakdown_rows_and_supporting_values():
    text = _overflowing(frozenset({1}))
    assert len(text) <= MAX_SUMMARY_CHARS
    assert "9,876.5 kWh" in text
    assert "XQ-" not in text and "21.5" not in text
    assert "나머지는 수치 항목에 있습니다" in text


def test_overflow_keeps_weather_values_of_calls_not_used_for_interpretation():
    assert "21.5°C" in _overflowing(frozenset())


def test_percent_difference_is_shown_as_percent_point_and_traces():
    name = "기간 평균 이용률 절대차(%p, 2025-01-01~2025-01-31 지상 > 2025-01-01~2025-01-31 수상)"
    rows = (
        figure("기간 평균 이용률", 14.51, "%", facility="BR-PV01"),
        figure("기간 평균 이용률", 11.49, "%", facility="BR-PV03"),
        {**figure(name, 3.0194, "%", facility=None), "period_start": None, "period_end": None},
    )
    text = summary_of("answered", rows)
    assert "3.0%p" in text and "14.5%" in text and "14.5%p" not in text
    answer = {"answer_summary": text, "figures": list(rows), "evidence": []}
    assert untraced_numbers(answer) == []
