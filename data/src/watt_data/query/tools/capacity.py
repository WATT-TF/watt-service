"""`get_capacity_factor` — 기간 평균 이용률·설비별 순위, 일사량 대비 효율.

- 이용률(기본): 01 `이용률` 열(설비-일 행)의 **단순평균 × 100**(%). 용량 가중 평균으로 바꾸지 않는다(제공 README_데이터사전).
  값이 빈 행은 영으로 채우지 않고 결측으로 센다.
- 효율(kwh_per_mj·kwh_per_kw_mj): 기간 합계끼리의 비율. 여러 설비는 날짜별 발전량 합 ÷ 그날 일사(일사는 날짜당 한 번).
  용량은 그날의 `설비용량_kW`(2026-04-01 변경 반영). 일사 결측·영, 발전량 행이 빠진 날은 분자·분모에서 함께 뺀다.
  설비용량은 `kwh_per_kw_mj`에만 쓰므로 용량이 빈 날도 그 지표에서만 뺀다. 안내 문장도 지표에 맞춘다.
- 설비별 값은 내림차순 순위(동률은 설비ID 오름차순). 항상 `CAPACITY_FACTOR_SIMPLE` 판정 대상(판정은 caveat 쪽).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from .. import metrics as m
from ..common import Evidence, ExcludedDays, ToolResult, Usage, ValueRow
from ..csv_io import number
from ..date_series import period_filter
from ..declaration import FACILITY_IDS, PERIOD, PERIOD_REQUIRED, Tool, ToolCall, ToolSpec, enum, frozen
from ..efficiency import efficiency_days, efficiency_formula, facility_efficiency_formula, ratio
from ..facility_days import (
    facility_coverage,
    facility_notes,
    filter_facilities,
    filter_text,
    select_rows,
    used_facility_ids,
)
from ..frames import COL_CAPACITY, COL_DATE, COL_FACILITY_ID, COL_GENERATION, COL_UNIT_FLAG, Frames, Row

SPEC = ToolSpec(
    name="get_capacity_factor",
    description=(
        "기간 평균 이용률(%, 이용률 단순평균)과 설비별 순위를 계산한다. "
        "metric으로 일사량 대비 효율(kwh_per_mj: kWh/MJ, kwh_per_kw_mj: kWh/kW/MJ)을 고를 수 있다."
    ),
    properties=frozen(
        {
            **PERIOD,
            "facility_ids": FACILITY_IDS,
            "metric": enum(m.names(m.CAPACITY_METRICS), "계산할 지표", default=m.CAPACITY_METRICS[0].name),
        }
    ),
    required=PERIOD_REQUIRED,
)

COL_UTILIZATION = m.FACILITY_METRICS[1].column or ""
F_UTILIZATION = f"mean({COL_UTILIZATION}) × 100 over 설비-일 행(용량 가중 없음)"
# notes는 숫자를 쓰지 않는다(요약에 옮겨져도 숫자 추적이 끊기지 않게)
NOTE_SIMPLE = "이용률은 설비-일 행의 단순평균이며 용량으로 가중하지 않았다"
NOTE_UTIL_BLANK = "이용률 값이 빈 설비-일은 영으로 채우지 않고 평균에서 뺐다"
NOTE_EXCLUDED = "일사가 없거나 영인 날과 대상 설비 행이 하나도 없는 날은 분자와 분모에서 함께 뺐다"
NOTE_EXCLUDED_PER_CAPACITY = (
    "일사가 없거나 영인 날, 대상 설비 행이 하나도 없는 날, 설비용량이 빠진 행이 있는 날은 분자와 분모에서 함께 뺐다"
)
NOTE_PARTIAL_EFFICIENCY = (
    "그날 행이 없는 설비가 있는 날은 행이 있는 설비만 더해 포함했다(행이 없는 설비를 채우지 않았다)"
)
NOTE_GROUP = "여러 설비는 날짜별 발전량 합을 그날 일사로 나눈 기준이다"


def run(call: ToolCall, frames: Frames) -> ToolResult:
    metric = m.METRICS[call.args["metric"]]
    included = call.members.included if call.members else ()
    picked = select_rows(frames.generation, included, call.window, frames.facility_periods)
    if metric.name == m.CAPACITY_METRICS[0].name:
        return _utilization(call, frames, picked.rows, picked.missing_days)
    return _efficiency(call, frames, metric, picked.rows, picked.missing_days)


def _usage(call: ToolCall, metric: m.Metric, rows: Sequence[Row], missing: int, **extra) -> Usage:
    selection = call.selection
    span = call.window or call.period
    return Usage(
        facilities=selection.facility_ids if selection else (),
        start=span.start if span else None,
        end=span.end if span else None,
        metrics=(metric.name,),
        zero_days=sum(1 for r in rows if number(r, COL_GENERATION) == 0),
        missing_days=missing,
        unit_corrected_rows=sum(1 for r in rows if str(r.get(COL_UNIT_FLAG, "")).strip().startswith("Y")),
        clipped=call.clipped,
        install_type_used=selection.install_type_used if selection else False,
        **extra,
    )


def _utilization(call: ToolCall, frames: Frames, rows: Sequence[Row], missing: int) -> ToolResult:
    metric = m.FACILITY_METRICS[1]
    observed = [(r, value * 100) for r in rows if (value := number(r, COL_UTILIZATION)) is not None]
    # 이용률만 빈 행은 발전량 결측(missing_days)과 섞지 않고 metric_missing(설비-일 수)으로 센다
    blank = len(rows) - len(observed)
    excluded = (ExcludedDays("metric_missing", blank),) if blank else ()
    used = used_facility_ids(call.members.included if call.members else (), (r for r, _ in observed))
    usage = _usage(call, metric, [r for r, _ in observed], missing, excluded_days=excluded, used_facilities=used)
    evidence = (_gen_evidence(call, frames, (COL_FACILITY_ID, COL_DATE, COL_UTILIZATION), len(rows)),)
    notes = (NOTE_SIMPLE, *((NOTE_UTIL_BLANK,) if blank else ()), *facility_notes(usage))
    if not observed:
        return ToolResult(SPEC.name, (), evidence, usage, facility_coverage(call, False), call.members, notes)
    bounds = (call.window.start, call.window.end) if call.window else (None, None)
    mean = sum(v for _, v in observed) / len(observed)
    days = len({r[COL_DATE] for r, _ in observed})
    total = ValueRow("기간 평균 이용률", mean, "%", F_UTILIZATION, None, *bounds, None, days)
    values = (total, *_rank_means(observed))
    coverage = "partial" if blank else facility_coverage(call, True)
    return ToolResult(SPEC.name, values, evidence, usage, coverage, call.members, notes)


def _rank_means(observed: Sequence[tuple[Row, float]]) -> list[ValueRow]:
    """설비별 이용률 평균(설비-일 행 단순평균) 내림차순, 동률은 설비ID 오름차순."""
    sums: dict[str, list[float]] = {}
    for row, value in observed:
        sums.setdefault(row[COL_FACILITY_ID], []).append(value)
    means = {fid: sum(v) / len(v) for fid, v in sums.items()}
    ordered = sorted(means.items(), key=lambda item: (-item[1], item[0]))
    return [
        ValueRow(fid, mean, "%", f"{F_UTILIZATION} by {COL_FACILITY_ID}", fid, rank=rank, observed_days=len(sums[fid]))
        for rank, (fid, mean) in enumerate(ordered, 1)
    ]


def _efficiency(call: ToolCall, frames: Frames, metric: m.Metric, rows: Sequence[Row], missing: int) -> ToolResult:
    included = call.members.included if call.members else ()
    per_capacity = metric.unit == "kWh/kW/MJ"
    found = efficiency_days(rows, frames.weather, included, frames.facility_periods, call.window, per_capacity)
    used = {(fid, d.day) for d in found.days for fid in d.by_facility}
    used_rows = [r for r in rows if (r[COL_FACILITY_ID], r[COL_DATE]) in used]
    usage = _usage(
        call,
        metric,
        used_rows,
        missing,
        weather_requested=True,
        irradiance_requested=True,
        excluded_days=found.excluded,
        used_facilities=used_facility_ids(included, used_rows),
    )
    gen_columns = (COL_FACILITY_ID, COL_DATE, COL_GENERATION, *((COL_CAPACITY,) if per_capacity else ()))
    evidence = (
        _gen_evidence(call, frames, gen_columns, len(rows)),
        Evidence(
            frames.file_name(m.WEATHER), period_filter(call.window), (COL_DATE, m.IRRADIANCE_COLUMN), found.weather_rows
        ),
    )
    notes = tuple(
        n
        for n, show in (
            (NOTE_EXCLUDED_PER_CAPACITY if per_capacity else NOTE_EXCLUDED, bool(found.excluded)),
            (NOTE_GROUP, len(included) > 1),
            (NOTE_PARTIAL_EFFICIENCY, any(d.missing for d in found.days)),
        )
        if show
    ) + tuple(facility_notes(usage))
    total = ratio(found.days, per_capacity)
    if total is None:  # 효율 값을 만들지 못했으면 수치에 기여한 설비가 없다
        return ToolResult(SPEC.name, (), evidence, replace(usage, used_facilities=()), "none", call.members, notes)
    bounds = (call.window.start, call.window.end) if call.window else (None, None)
    unit, formula = metric.unit or "", efficiency_formula(metric.formula, per_capacity)
    by_facility = facility_efficiency_formula(f"{metric.formula} by {COL_FACILITY_ID}", per_capacity)
    values = [ValueRow(f"기간 {metric.name}", total, unit, formula, None, *bounds, None, len(found.days))]
    per_facility = [(fid, ratio(found.days, per_capacity, fid)) for fid in included]
    ranked = sorted(((fid, v) for fid, v in per_facility if v is not None), key=lambda item: (-item[1], item[0]))
    for rank, (fid, value) in enumerate(ranked, 1):
        days = sum(1 for d in found.days if fid in d.by_facility)
        values.append(ValueRow(fid, value, unit, by_facility, fid, rank=rank, observed_days=days))
    partial = bool(found.excluded) or facility_coverage(call, True) == "partial"
    return ToolResult(SPEC.name, tuple(values), evidence, usage, "partial" if partial else "full", call.members, notes)


def _gen_evidence(call: ToolCall, frames: Frames, columns: tuple[str, ...], row_count: int) -> Evidence:
    return Evidence(
        frames.file_name(m.GENERATION), filter_text(filter_facilities(call), call.window), columns, row_count
    )


TOOL = Tool(SPEC, run)
