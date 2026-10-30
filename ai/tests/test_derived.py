"""파생 수치(`core.derived`) — 발동 조건(같은 종류 호출 정확히 2개), 절대차·양방향 비율, °C·분모 0. 합성 값만 쓴다."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from watt_ai.core.derived import derived_figures


def _fakes():
    path = Path(__file__).with_name("assembly_fakes.py")
    spec = importlib.util.spec_from_file_location("assembly_fakes", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("assembly_fakes", module)
    spec.loader.exec_module(module)
    return module


fx = _fakes()


def _gen(start: str, value: float, **extra) -> object:
    args = {"start_date": start, "end_date": start, "facility_ids": ["BR-PV01"], **extra}
    return fx.executed("get_generation", args, fx.result([fx.total(value)]))


def test_two_periods_give_abs_difference_and_both_ratios():
    figures = derived_figures([_gen("2025-02", 80.0), _gen("2025-01", 100.0)], [0, 1])
    by_unit = {}
    for figure in figures:
        by_unit.setdefault(figure.unit, []).append(figure.value)
    assert by_unit["kWh"] == [20.0]  # b − a = −20 → 절댓값
    assert by_unit["배"] == [pytest.approx(1.25), pytest.approx(0.8)]
    assert all(f.facility_id is None and f.period_start is None and f.period_end is None for f in figures)
    assert all(f.source_ref == 1 for f in figures)  # 뒤 호출 값의 근거 줄
    assert "2025-02" in figures[0].formula and "2025-01" in figures[0].formula


def test_three_calls_of_same_kind_give_nothing():
    calls = [_gen("2025-01", 1.0), _gen("2025-02", 2.0), _gen("2025-03", 3.0)]
    assert derived_figures(calls, [0, 1, 2]) == []


def test_other_value_basis_is_another_kind_and_keeps_the_pair():
    calls = [_gen("2025-01", 10.0), _gen("2025-02", 20.0), _gen("2025-01", 10.0, value_basis="원본")]
    figures = derived_figures(calls, [0, 1, 2])
    assert [f.unit for f in figures] == ["kWh", "배", "배"]


def test_explicit_default_argument_is_the_same_kind():
    calls = [_gen("2025-01", 10.0, value_basis="보정"), _gen("2025-02", 20.0)]
    assert len(derived_figures(calls, [0, 1])) == 3


def test_same_scope_twice_is_not_a_comparison():
    assert derived_figures([_gen("2025-01", 1.0), _gen("2025-01", 1.0)], [0, 1]) == []


def test_zero_denominator_drops_only_that_ratio():
    figures = derived_figures([_gen("2025-01", 0.0), _gen("2025-02", 5.0)], [0, 1])
    assert [(f.unit, f.value) for f in figures] == [("kWh", 5.0), ("배", 0.0)]


def test_temperature_has_difference_but_no_ratio():
    def weather(start: str, value: float):
        args = {"metric": "평균기온", "aggregation": "mean", "start_date": start, "end_date": start}
        res = fx.result([fx.total(value, "°C", "평균기온")], used=(), facility_tool=False, tool="get_weather")
        return fx.executed("get_weather", args, res)

    figures = derived_figures([weather("2025-01", 2.0), weather("2025-02", 5.0)], [0, 1])
    assert [(f.unit, f.value) for f in figures] == [("°C", 3.0)]


def test_only_summary_row_is_compared_not_facility_rows():
    from watt_data.query.common import ValueRow

    def call(start: str, value: float):
        rows = [ValueRow("BR-PV01", value, "kWh", "by", "BR-PV01", rank=1), fx.total(value)]
        args = {"start_date": start, "end_date": start}
        return fx.executed("get_generation", args, fx.result(rows))

    figures = derived_figures([call("2025-01", 1.0), call("2025-02", 3.0)], [0, 1])
    assert len(figures) == 3
