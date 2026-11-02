"""요약의 계산 기준 절(`core.summary_basis`): 합성 도구 결과로 절 구성·길이 상한을 본다."""

from __future__ import annotations

from datetime import date

from watt_ai.core.execution import ExecutedCall
from watt_ai.core.planning import PlannedCall
from watt_ai.core.summary_basis import MAX_BASIS_CHARS, basis_clauses, formula_clause
from watt_data.query.common import Evidence, ToolResult, Usage, ValueRow

DAY = date(2025, 1, 3)


def call(values=(), used=("AA-PV01",), notes=(), **args) -> ExecutedCall:
    usage = Usage(tuple(used), None, None, ("발전량",), used_facilities=tuple(used))
    evidence = (Evidence("01_보령태양광_발전량_일별.csv", "f", ("x",), 1),)
    return ExecutedCall(
        PlannedCall("x", args), ToolResult("x", tuple(values), evidence, usage, "full", notes=tuple(notes))
    )


def row(label="합계", rank=None, missing=()) -> ValueRow:
    return ValueRow(label, 1.0, "kWh", "f", None, DAY, DAY, rank, missing_facilities=tuple(missing))


def figure(formula="sum(x)") -> dict:
    return {"formula": formula}


def test_single_formula_is_quoted_and_mixed_or_digit_formula_is_not():
    assert formula_clause([figure()]) == ["산식: sum(x)"]
    assert "참고" in formula_clause([figure(), figure("mean(x)")])[0]
    assert "참고" in formula_clause([figure("sum(x_07to18)")])[0]


def test_no_figures_has_no_formula_clause():
    assert formula_clause([]) == []


def test_missing_facilities_are_listed():
    clauses = basis_clauses([call([row(rank=1, missing=["AA-PV02"]), row(rank=2, missing=["AA-PV02"])])])
    assert "행이 없는 날이 있는 설비: AA-PV02" in clauses


def test_included_facilities_only_when_several():
    assert not any("포함 설비" in c for c in basis_clauses([call()]))
    assert "포함 설비: AA-PV01, AA-PV02" in basis_clauses([call(used=("AA-PV01", "AA-PV02"))])


def test_condition_clause_comes_from_call_arguments():
    item = call(condition_metric="강수량", operator=">=", threshold=7)
    assert "조건: 강수량 >= 7" in basis_clauses([item])


def test_ranking_and_extreme_rows_state_observed_basis():
    assert "관측된 유효 데이터 기준" in basis_clauses([call([row(rank=1)])])
    assert "관측된 유효 데이터 기준" in basis_clauses([call([row("최고 월")])])
    assert "관측된 유효 데이터 기준" not in basis_clauses([call([row()])])
    facility_rank = ValueRow("AA-PV01", 1.0, "kWh", "f", None, DAY, date(2025, 1, 31), 1)
    assert "관측된 유효 데이터 기준" not in basis_clauses([call([facility_rank])])
    no_period = ValueRow("AA-PV01", 1.0, "kWh", "f", rank=1)
    assert "관측된 유효 데이터 기준" not in basis_clauses([call([no_period])])


def test_notes_with_digits_are_skipped():
    assert basis_clauses([call(notes=["숫자 3 있음", "숫자 없음"])]) == ["숫자 없음"]


def test_clauses_stay_within_limit_keeping_earlier_ones():
    notes = [f"안내 문장 {chr(0xAC00 + i)} " * 8 for i in range(20)]
    clauses = basis_clauses([call(notes=notes)], first=formula_clause([figure()]))
    assert clauses[0] == "산식: sum(x)"
    assert sum(len(c) + 2 for c in clauses) <= MAX_BASIS_CHARS + 2
