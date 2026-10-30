"""Data-period boundary dates in summary tracing (DEC-20261028-04 보완 7, team policy). 합성 입력만 쓴다."""

from __future__ import annotations

from pathlib import Path

from watt_ai.eval.score_markdown import _spans_line
from watt_ai.eval.score_spans import DataSpans, boundary_dates, describe, load_spans
from watt_ai.eval.score_trace import trace_summary

SPANS = DataSpans(
    common=("2023-11-01", "2026-08-31"),
    facilities={"BR-PV03": ("2023-11-01", "2026-08-31"), "BR-PV06": ("2026-04-01", "2026-08-31")},
    columns={("02", "일사합_MJm2"): ("2024-03-07", "2025-12-31"), ("01", "발전량_kWh"): ("2023-11-01", "2026-08-31")},
)
GEN = {"source_file": "01_발전량.csv", "filter": "설비ID in [BR-PV03] and 2025-01-01<=일자<=2025-01-31",
       "columns": ["설비ID", "일자", "발전량_kWh"], "row_count": 31}  # fmt: skip
IRR = {"source_file": "02_ASOS.csv", "filter": "2024-02-01<=일자<=2024-03-31",
       "columns": ["일자", "일사합_MJm2"], "row_count": 60}  # fmt: skip


def _answer(summary: str, evidence: list[dict]) -> dict:
    return {"answer_summary": summary, "figures": [], "evidence": evidence}


def _categories(trace: dict) -> dict[str, str]:
    return {t["text"]: t["category"] for t in trace["traced"]}


def test_metric_boundary_needs_that_column_in_the_answers_evidence():
    summary = "일사 자료는 2024-03-07부터 있습니다."
    with_column = trace_summary(_answer(summary, [IRR]), SPANS)
    assert _categories(with_column) == {"2024-03-07": "데이터 기간"} and with_column["untraced"] == []
    # 발전량만 답했는데 일사 시작일을 쓰면 추적하지 않는다(데이터 전체의 경계를 다 받지 않는다)
    without = trace_summary(_answer(summary, [GEN]), SPANS)
    assert without["untraced"] == ["2024-03-07"] and without["auto_ok"] is False


def test_outer_neighbour_day_is_the_same_boundary():
    # 명세 07 도전 문항 검증 포인트: "2024-03-06 이전은 일사 없음"
    trace = trace_summary(_answer("2024-03-06 이전은 일사 관측이 없습니다.", [IRR]), SPANS)
    assert _categories(trace) == {"2024-03-06": "데이터 기간"}


def test_facility_boundary_needs_that_facility_in_an_evidence_filter():
    named = {**GEN, "filter": "설비ID in [BR-PV06] and 2025-01-01<=일자<=2025-01-31", "row_count": 0}
    summary = "BR-PV06 데이터는 2026-04-01부터 있습니다. 2026년 4월 이후 기간으로 다시 물어보세요."
    trace = trace_summary(_answer(summary, [named]), SPANS)
    assert trace["untraced"] == []
    assert _categories(trace) == {
        "2026-04-01": "데이터 기간",
        "BR-PV06": "설비",
        "2026년": "데이터 기간",
        "4월": "데이터 기간",
    }
    # 그 설비가 evidence에 없으면(다른 설비만 조회) 설비 경계 날짜는 추적하지 않는다
    other = trace_summary(_answer(summary, [GEN]), SPANS)
    assert "2026-04-01" in other["untraced"]


def test_common_support_span_is_allowed_without_evidence():
    # refuse 도구는 근거 줄을 내지 않는다(DEC-04 보완 7)
    trace = trace_summary(_answer("제공 데이터 기간은 2023-11-01~2026-08-31입니다.", []), SPANS)
    assert _categories(trace) == {"2023-11-01": "데이터 기간", "2026-08-31": "데이터 기간"}


def test_without_spans_boundary_dates_stay_untraced():
    trace = trace_summary(_answer("제공 데이터 기간은 2023-11-01부터입니다.", []))
    assert trace["untraced"] == ["2023-11-01"]


def test_answers_own_period_is_still_reported_as_period():
    trace = trace_summary(_answer("2025-01-31까지 계산했습니다.", [GEN]), SPANS)
    assert _categories(trace) == {"2025-01-31": "기간"}


def test_boundary_dates_use_only_columns_of_that_file():
    wrong_file = {**IRR, "source_file": "04_통합.csv"}  # 04에는 이 열의 경계를 계산하지 않았다
    assert "2024-03-07" not in boundary_dates(_answer("", [wrong_file]), SPANS)
    assert "2024-03-07" in boundary_dates(_answer("", [IRR]), SPANS)


def _write(path: Path, header: str, rows: list[str]) -> None:
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8-sig")


def test_load_spans_computes_spans_from_the_files(tmp_path: Path):
    days = [f"2024-01-{d:02d}" for d in range(1, 11)]
    gen = [f"BR-PV01,{d},1" for d in days] + [f"BR-PV06,{d},1" for d in days[4:]]
    _write(tmp_path / "01.csv", "설비ID,일자,발전량_kWh", gen)
    # 기온: 공통 기간 밖(2023-12-31)에도 값이 있다 → 공통 기간으로 자른다.
    # 일사: 01-03부터. 적설: 이틀만 값(희소 열) → 경계를 만들지 않는다
    weather = ["2023-12-31,1,,"] + [
        f"{d},1,{'' if i < 2 else '5'},{'3' if i in (3, 8) else ''}" for i, d in enumerate(days)
    ]
    _write(tmp_path / "02.csv", "일자,평균기온_C,일사합_MJm2,적설최대_cm", weather)
    spans = load_spans({"01": tmp_path / "01.csv", "02": tmp_path / "02.csv"})
    assert spans.common == ("2024-01-01", "2024-01-10")
    assert spans.facilities == {"BR-PV01": ("2024-01-01", "2024-01-10"), "BR-PV06": ("2024-01-05", "2024-01-10")}
    assert spans.columns[("02", "평균기온_C")] == ("2024-01-01", "2024-01-10")
    assert spans.columns[("02", "일사합_MJm2")] == ("2024-01-03", "2024-01-10")
    assert ("02", "적설최대_cm") not in spans.columns


def test_report_records_whether_spans_were_used():
    assert describe(None) == {"available": False}
    described = describe(SPANS)
    assert described == {"available": True, "common": ["2023-11-01", "2026-08-31"], "facilities": 2, "columns": 2}
    assert "추적하지 않았다" in _spans_line(describe(None)) and "2023-11-01~2026-08-31" in _spans_line(described)
