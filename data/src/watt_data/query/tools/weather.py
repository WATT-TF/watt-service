"""`get_weather` — 보령 ASOS 기상 항목 1개의 기간 집계(날짜당 1행).

계산 관례(제공 README_데이터사전): 기상은 02 날짜당 한 값으로 집계하고 설비 수만큼 중복 합산하지 않는다.
값이 빈 날(일사·일조 결측 등)과 행이 없는 날(제공 기상 기간 밖)은 0으로 채우지 않고 빼서 그 일수를 남긴다.
max·min이면 그 값이 나온 날도 함께 돌려준다.
적설은 눈이 관측된 날만 값이 있다. 빈 날은 결측이 아니라 기록 없음이며 0으로 채우지 않는다(주최 측 회신 2026-10-29).
"""

from __future__ import annotations

from .. import metrics as m
from ..common import ToolResult, Usage
from ..date_series import (
    aggregate_row,
    excluded_days,
    read_series,
    series_coverage,
    series_evidence,
    series_notes,
)
from ..declaration import AGGREGATION, PERIOD, PERIOD_REQUIRED, Tool, ToolCall, ToolSpec, enum, frozen
from ..frames import Frames

SPEC = ToolSpec(
    name="get_weather",
    description=(
        "보령 ASOS 기상 항목 1개를 기간 집계한다(날짜당 값 1개, 설비 수만큼 중복 합산하지 않음). "
        "max·min이면 그 값의 날짜도 준다. 여러 날짜의 순위는 get_daily_ranking을 쓴다."
    ),
    properties=frozen(
        {"metric": enum(m.names(m.WEATHER_OUTPUT_METRICS), "기상 항목"), "aggregation": AGGREGATION, **PERIOD}
    ),
    required=("metric", "aggregation", *PERIOD_REQUIRED),
)


def run(call: ToolCall, frames: Frames) -> ToolResult:
    metric = m.METRICS[call.args["metric"]]
    column, unit = metric.column or "", metric.unit or ""
    series = read_series(frames.weather, column, call.window)
    span = call.window or call.period
    usage = Usage(
        facilities=(),
        start=span.start if span else None,
        end=span.end if span else None,
        metrics=(metric.name,),
        weather_requested=True,
        irradiance_requested=m.uses_irradiance(metric),
        clipped=call.clipped,
        excluded_days=excluded_days(series),
        used_facilities=(),  # 날짜당 값 하나(설비 값이 아님)
    )
    evidence = (series_evidence(frames.file_name(m.WEATHER), column, series, call.window),)
    coverage = series_coverage(series, call.clipped)
    if not series.values:
        notes = (*series_notes(series, call.clipped, False), *_sparse_notes(metric, series.rows_read > 0, empty=True))
        return ToolResult(SPEC.name, (), evidence, usage, coverage, None, notes)
    row, result = aggregate_row(series, call.args["aggregation"], unit, column, call.window)
    notes = (*series_notes(series, call.clipped, result.tie), *_sparse_notes(metric, True, empty=False))
    return ToolResult(SPEC.name, (row,), evidence, usage, coverage, None, notes)


def _sparse_notes(metric: m.Metric, has_rows: bool, *, empty: bool) -> tuple[str, ...]:
    """관측된 날만 값이 있는 지표(적설). 빈 날은 결측이 아니라 기록 없음이며 영으로 채우지 않는다(숫자 없는 문장)."""
    if not metric.sparse or not has_rows:
        return ()
    if empty:
        return (f"요청 기간에 {metric.name} 기록이 없다(빈 날을 영으로 채우지 않았다)",)
    return (f"{metric.name}은 관측된 날만 값이 있어 빈 날은 기록 없음으로 보고 계산에서 뺐다",)


TOOL = Tool(SPEC, run)
