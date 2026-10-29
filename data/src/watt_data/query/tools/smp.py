"""`get_smp` — 육지 SMP 기간 평균과 최고·최저일.

계산 관례(제공 README_데이터사전): SMP의 기간 평균은 날짜별 값의 단순평균이다(설비 행 수만큼 가중하지 않는다).
값이 빈 날과 행이 없는 날은 0으로 채우지 않고 빼서 그 일수를 남긴다. 사용한 열 이름을 `formula`에 그대로 쓴다.
"""

from __future__ import annotations

from .. import metrics as m
from ..common import ToolResult, Usage, ValueRow
from ..date_series import (
    DaySeries,
    aggregate,
    aggregate_row,
    excluded_days,
    read_series,
    series_coverage,
    series_evidence,
    series_notes,
)
from ..declaration import PERIOD, PERIOD_REQUIRED, Tool, ToolCall, ToolSpec, enum, frozen
from ..frames import Frames

SPEC = ToolSpec(
    name="get_smp",
    description="육지 SMP(원/kWh)의 기간 평균(날짜 단순평균)과 최고·최저일을 구한다. kind로 SMP 종류를 고른다.",
    properties=frozen({"kind": enum(list(m.SMP_KINDS), "주간평균은 07~18시 평균(정산 추정에 쓰는 값)"), **PERIOD}),
    required=("kind", *PERIOD_REQUIRED),
)

UNIT = m.SMP_METRIC.unit or ""
LABEL_HIGH, LABEL_LOW = "최고일", "최저일"


def run(call: ToolCall, frames: Frames) -> ToolResult:
    column = m.SMP_KINDS[call.args["kind"]]
    series = read_series(frames.smp, column, call.window)
    span = call.window or call.period
    usage = Usage(
        facilities=(),
        start=span.start if span else None,
        end=span.end if span else None,
        metrics=(m.SMP_METRIC.name,),
        clipped=call.clipped,
        excluded_days=excluded_days(series),
        used_facilities=(),  # 날짜당 값 하나(설비 값이 아님)
    )
    evidence = (series_evidence(frames.file_name(m.SMP), column, series, call.window),)
    coverage = series_coverage(series, call.clipped)
    if not series.values:
        return ToolResult(SPEC.name, (), evidence, usage, coverage, None, series_notes(series, call.clipped, False))
    mean, _ = aggregate_row(series, "mean", UNIT, column, call.window)
    high, low = _extreme(series, "max", column), _extreme(series, "min", column)
    tie = any(aggregate(series.values, how).tie for how in ("max", "min"))
    notes = series_notes(series, call.clipped, tie)
    return ToolResult(SPEC.name, (_period_mean(mean), high, low), evidence, usage, coverage, None, notes)


def _period_mean(mean: ValueRow) -> ValueRow:
    return ValueRow(
        "기간 평균",
        mean.value,
        mean.unit,
        mean.formula,
        None,
        mean.period_start,
        mean.period_end,
        None,
        mean.observed_days,
    )


def _extreme(series: DaySeries, how: str, column: str) -> ValueRow:
    """최고일·최저일: 값과 그 날짜(동률이면 가장 이른 날)."""
    row, _ = aggregate_row(series, how, UNIT, column, None)
    label = LABEL_HIGH if how == "max" else LABEL_LOW
    return ValueRow(
        label, row.value, row.unit, row.formula, None, row.period_start, row.period_end, None, row.observed_days
    )


TOOL = Tool(SPEC, run)
