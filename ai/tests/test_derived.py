"""파생 수치(`core.derived`) — 발동 조건(같은 종류 호출 정확히 2개, `compare.derivable`), 절대차·양방향 비율과 이름.

합성 값만 쓴다. 값 계산·대표 값·파생 가능 판정 자체는 data `test_compare.py`가 본다.
"""

from __future__ import annotations

import calendar
import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

from watt_ai.core.assembly import call_figures
from watt_ai.core.derived import derived_figures, display_unit
from watt_data.query.common import ValueRow


def _fakes():
    path = Path(__file__).with_name("assembly_fakes.py")
    spec = importlib.util.spec_from_file_location("assembly_fakes", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("assembly_fakes", module)
    spec.loader.exec_module(module)
    return module


fx = _fakes()
JAN = "2025-01-01~2025-01-31 BR-PV01"
FEB = "2025-02-01~2025-02-28 BR-PV01"


@pytest.fixture
def frames(tmp_path):
    """BR-PV01 2025-01-01~2025-03-31 매일 행(설비·발전량 데이터 기간이 1~3월 전체)."""
    days = [f"2025-{m:02d}-{d:02d}" for m in (1, 2, 3) for d in range(1, calendar.monthrange(2025, m)[1] + 1)]
    return fx.synthetic_frames(tmp_path, days)


def _month(text: str) -> tuple[date, date]:
    year, month = map(int, text.split("-"))
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def _gen(start: str, value: float, **extra) -> object:
    args = {"start_date": start, "end_date": start, "facility_ids": ["BR-PV01"], **extra}
    period = _month(start)
    return fx.executed("get_generation", args, fx.result([fx.total(value, period=period)], period=period))


def test_two_periods_give_abs_difference_and_both_ratios(frames):
    figures = derived_figures([_gen("2025-02", 80.0), _gen("2025-01", 100.0)], [0, 1], frames)
    assert [(f.unit, f.value) for f in figures] == [
        ("kWh", 20.0),
        ("배", pytest.approx(1.25)),
        ("배", pytest.approx(0.8)),
    ]
    assert all(f.facility_id is None and f.period_start is None and f.period_end is None for f in figures)
    assert all(f.source_ref == 1 for f in figures)  # 뒤 호출 대표 값의 근거 줄
    # 이름: 절대차는 큰 쪽 > 작은 쪽, 비율은 분자 ÷ 분모(DEC-20261030-01 결정 5). 범위는 실제 계산 기간
    assert [f.name for f in figures] == [
        f"기간 합계 절대차({JAN} > {FEB})",
        f"기간 합계 비율({JAN} ÷ {FEB})",
        f"기간 합계 비율({FEB} ÷ {JAN})",
    ]
    assert figures[0].formula == f"|({JAN}) − ({FEB})| of sum(x)"  # 계산식은 |b − a|


def test_equal_values_are_named_with_equals(frames):
    figures = derived_figures([_gen("2025-01", 7.0), _gen("2025-02", 7.0)], [0, 1], frames)
    assert figures[0].name == f"기간 합계 절대차({FEB} = {JAN})" and figures[0].value == 0.0


def test_three_calls_of_same_kind_give_nothing(frames):
    calls = [_gen("2025-01", 1.0), _gen("2025-02", 2.0), _gen("2025-03", 3.0)]
    assert derived_figures(calls, [0, 1, 2], frames) == []


def test_other_value_basis_is_another_kind_and_keeps_the_pair(frames):
    calls = [_gen("2025-01", 10.0), _gen("2025-02", 20.0), _gen("2025-01", 10.0, value_basis="원본")]
    figures = derived_figures(calls, [0, 1, 2], frames)
    assert [f.unit for f in figures] == ["kWh", "배", "배"]


def test_explicit_default_argument_is_the_same_kind(frames):
    calls = [_gen("2025-01", 10.0, value_basis="보정"), _gen("2025-02", 20.0)]
    assert len(derived_figures(calls, [0, 1], frames)) == 3


def test_same_scope_twice_is_not_a_comparison(frames):
    assert derived_figures([_gen("2025-01", 1.0), _gen("2025-01", 1.0)], [0, 1], frames) == []


def test_zero_denominator_drops_only_that_ratio(frames):
    figures = derived_figures([_gen("2025-01", 0.0), _gen("2025-02", 5.0)], [0, 1], frames)
    assert [(f.unit, f.value) for f in figures] == [("kWh", 5.0), ("배", 0.0)]


def test_weather_calls_keep_their_values_but_are_not_derived(frames):
    # 결정 8: 기상 호출은 각 기간 값만 figure로 내고 절대차·비율은 내지 않는다
    def weather(start: str, value: float):
        args = {"metric": "일사량", "aggregation": "sum", "start_date": start, "end_date": start}
        period = _month(start)
        rows = [fx.total(value, "MJ/m2", "합계", period=period)]
        return fx.executed(
            "get_weather", args, fx.result(rows, used=(), facility_tool=False, tool="get_weather", period=period)
        )

    calls = [weather("2025-01", 2.0), weather("2025-02", 5.0)]
    assert derived_figures(calls, [0, 1], frames) == []
    assert [f.value for item in calls for f in call_figures(item.result, 0)] == [2.0, 5.0]


def test_call_whose_period_is_shortened_is_not_derived(frames):
    # 결정 9: BR-PV01 데이터는 2025-01-01부터라 2024-12-15~2025-01-14는 실제 계산 기간이 요청보다 짧다
    period = (date(2024, 12, 15), date(2025, 1, 14))
    args = {"start_date": "2024-12-15", "end_date": "2025-01-14", "facility_ids": ["BR-PV01"]}
    short = fx.executed("get_generation", args, fx.result([fx.total(1.0, period=period)], period=period))
    assert derived_figures([short, _gen("2025-02", 2.0)], [0, 1], frames) == []


def test_only_summary_row_is_compared_not_facility_rows(frames):
    def call(start: str, value: float):
        period = _month(start)
        rows = [ValueRow("BR-PV01", value, "kWh", "by", "BR-PV01", rank=1), fx.total(value, period=period)]
        args = {"start_date": start, "end_date": start}
        return fx.executed("get_generation", args, fx.result(rows, period=period))

    figures = derived_figures([call("2025-01", 1.0), call("2025-02", 3.0)], [0, 1], frames)
    assert len(figures) == 3


def test_multi_month_series_has_no_representative_value(frames):
    # 월별 시계열 2개월은 대표 값이 없다(첫 달끼리 비교하지 않는다, #46 리뷰 3)
    def series(facility_id: str, jan: float, feb: float):
        rows = [
            ValueRow("2025-01", jan, "kWh", "sum", None, *_month("2025-01")),
            ValueRow("2025-02", feb, "kWh", "sum", None, *_month("2025-02")),
        ]
        args = {"metric": "발전량", "start_date": "2025-01", "end_date": "2025-02", "facility_ids": [facility_id]}
        res = fx.result(rows, tool="get_monthly_series", period=(date(2025, 1, 1), date(2025, 2, 28)))
        return fx.executed("get_monthly_series", args, res)

    assert derived_figures([series("BR-PV01", 1.0, 2.0), series("BR-PV03", 3.0, 4.0)], [0, 1], frames) == []


def test_same_request_with_a_facility_missing_on_one_side_is_not_derived(tmp_path):
    # 결정 10: 같은 두 설비를 요청했는데 1월은 BR-PV03이 빠지고(그 기간 데이터 없음) 3월은 들어간다 → 1기 합계 vs 2기 합계
    def days(*months: int) -> list[str]:
        return [f"2025-{m:02d}-{d:02d}" for m in months for d in range(1, calendar.monthrange(2025, m)[1] + 1)]

    frames = fx.synthetic_frames(tmp_path, days(1, 2, 3), more={"BR-PV03": days(3)})

    def call(month: str, value: float, used: tuple[str, ...], excluded: tuple[str, ...] = ()):
        period = _month(month)
        args = {"start_date": month, "end_date": month, "facility_ids": ["BR-PV01", "BR-PV03"]}
        res = fx.result([fx.total(value, period=period)], used=used, period=period, excluded=excluded)
        return fx.executed("get_generation", args, res)

    jan = call("2025-01", 1.0, ("BR-PV01",), ("BR-PV03",))
    feb = call("2025-02", 2.0, ("BR-PV01",), ("BR-PV03",))
    mar = call("2025-03", 5.0, ("BR-PV01", "BR-PV03"))
    assert derived_figures([jan, mar], [0, 1], frames) == []
    assert len(derived_figures([jan, feb], [0, 1], frames)) == 3  # 양쪽에서 같은 설비가 빠지면 파생한다


def _rate(start: str, value: float) -> object:
    args = {"start_date": start, "end_date": start, "facility_ids": ["BR-PV01"]}
    period = _month(start)
    row = fx.total(value, unit="%", label="기간 평균 이용률", period=period)
    return fx.executed("get_capacity_factor", args, fx.result([row], period=period, tool="get_capacity_factor"))


def test_percent_difference_is_named_percent_point_but_keeps_unit(frames):
    # 결정 2 보완: %인 값끼리 뺀 값은 뜻이 %p다. 06 enum에 %p가 없어 unit은 %, 이름과 요약에 %p
    figures = derived_figures([_rate("2025-01", 12.5), _rate("2025-02", 15.0)], [0, 1], frames)
    diff, *ratios = figures
    assert (diff.unit, diff.value) == ("%", pytest.approx(2.5))
    assert diff.name == f"기간 평균 이용률 절대차(%p, {FEB} > {JAN})"
    assert display_unit(diff.to_dict()) == "%p"
    assert all(r.unit == "배" and "%p" not in r.name for r in ratios)


def test_display_unit_keeps_other_units():
    assert display_unit({"name": "기간 합계 절대차(a > b)", "unit": "kWh"}) == "kWh"
    assert display_unit({"name": "기간 평균 이용률", "unit": "%"}) == "%"  # 절대차가 아닌 % 값
