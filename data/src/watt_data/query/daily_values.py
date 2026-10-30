"""항목 하나를 '날짜 → 값'으로 바꾼다. 날짜별 순위와 조건부 집계가 같이 쓴다.

항목별 하루 값(확정 스키마 7절, 조건부 근거 합의 v0.5 2-1절 — 주최 측 회신 2026-10-29):
- 발전량·추정정산액: 고른 설비의 날짜별 합. 그날 대상 설비 행이 **하나라도 있으면** 있는 행만 더해 후보로 둔다.
  값이 빈 행은 합계에 0으로 들어간다(데이터사전 "결측 행은 합계에 포함"). 행이 하나도 없는 날만 뺀다(`generation_missing`,
  0으로 채우지 않음). 그날 데이터 기간 안인데 행 자체가 없는 설비는 `missing_facilities[날짜]`에 남긴다(요약 문장용).
  순위·최댓값·최솟값·합계·평균이 모두 이 기준이다. 추정정산액은 SMP가 없는 날도 뺀다.
- 이용률: 그날 설비 행의 단순평균 × 100(용량 가중 없음). 값이 빈 행은 평균에서 뺀다(`metric_missing`, 설비-일 수).
- 기상·SMP: 02·03의 날짜당 한 값. 값이 빈 날(`metric_missing`)과 행이 없는 날(`no_row`)은 뺀다.
  적설은 관측된 날만 값이 있으므로 빈 날은 뺀 날로 세지 않는다(기록 없음).
- 효율(kwh_per_mj·kwh_per_kw_mj): 그날 설비 발전량 합 ÷ 그날 일사(후자는 ÷ 그날 설비용량 × 일사의 합).

`only`(조건 만족일)를 주면 그 날만 후보로 본다. 뺀 날의 일수와 결측 설비-일은 후보 날만 센다. 대상 근거는 `filter`에
조건 만족일 문구를 덧붙이고 그 날의 행만 센다(`row_count` = filter가 선택하는 원천 행 수, 조건부 근거 합의 2026-10-29).
0은 값이다. 행이 없는 날을 0으로 채우지 않는다.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import metrics as m
from .common import Evidence, ExcludedDays, Usage
from .condition import Condition, ConditionDays, DaySelection
from .csv_io import number
from .date_series import DaySeries, period_filter, read_series, series_evidence
from .declaration import ToolCall
from .efficiency import efficiency_days, efficiency_formula
from .facility_days import filter_facilities, filter_text, select_rows, used_facility_ids
from .frames import COL_CAPACITY, COL_DATE, COL_FACILITY_ID, COL_GENERATION, COL_UNIT_FLAG, Frames, Row
from .records import DayCount
from .selection import Period

GENERATION, UTILIZATION, SETTLEMENT = m.FACILITY_METRICS
COL_UTILIZATION, COL_SMP = UTILIZATION.column or "", m.SMP_METRIC.column or ""
PER_CAPACITY_UNIT = m.EFFICIENCY_METRICS[1].unit
Periods = Mapping[str, tuple[date, date]]


@dataclass(frozen=True)
class DailyValues:
    """후보 날의 날짜별 값(날짜 오름차순)과 그 값을 만드는 데 쓴 재료.

    - `rows`: 값 계산에 쓴 01 행(설비 기여·발전량 영·단위 보정 집계용). 기상·SMP는 비어 있다.
    - `excluded`: 후보 날 중 값을 만들지 못해 뺀 날의 사유별 일수.
    - `missing_days`: 후보 날에서 발전량 행이 없거나 값이 빈 설비-일 수(`Usage.missing_days`).
    - `missing_facilities`: 값을 낸 날 → 그날 데이터 기간 안인데 01 행 자체가 없는 설비(발전량·추정정산액·효율).
    """

    values: Mapping[str, float]
    unit: str
    formula: str
    rows: tuple[Row, ...] = ()
    excluded: tuple[ExcludedDays, ...] = ()
    evidence: tuple[Evidence, ...] = ()
    missing_days: int = 0
    missing_facilities: Mapping[str, tuple[str, ...]] = field(default_factory=dict)


def daily_values(
    call: ToolCall,
    frames: Frames,
    metric: m.Metric,
    only: DaySelection | None = None,
) -> DailyValues:
    if metric.name in m.names(m.EFFICIENCY_METRICS):
        return _efficiency(call, frames, metric, only)
    if metric.per_facility:
        return _facility(call, frames, metric, only)
    return _series(call, frames, metric, only)


def daily_usage(
    call: ToolCall,
    metric: m.Metric,
    condition: Condition | None,
    daily: DailyValues,
    judged: ConditionDays | None,
    day_counts: tuple[DayCount, ...] = (),
) -> Usage:
    """판정 재료. 발전량 영·단위 보정 행·누락·기여 설비는 하루 값을 계산한 후보 날 전체(`daily.rows`) 기준이다.

    순위·최고·최저는 후보 날을 모두 계산해 고르므로 답에 내지 않은 날의 행도 계산에 쓴 행이다(데이터사전
    `ZERO_OR_MISSING_DAYS` 적용 조건 "계산에 쓴 설비·기간(또는 선택한 날짜)", 주최 측 회신 2026-10-29
    "계산에 쓴 행", DEC-04 2절 "그룹으로 선택했지만 짧은 이력 설비가 실제 계산에 포함됨"). 조건이 있으면
    후보 날은 조건을 만족한 날이다. 순위·최고·최저에 이 회신을 적용한 것은 팀 해석이다(DEC-04 보완 8).
    """
    selection = call.selection if metric.per_facility else None
    included = call.members.included if call.members else ()
    efficiency = metric.name in m.names(m.EFFICIENCY_METRICS)
    cond = condition.metric if condition else None
    span = call.window or call.period
    return Usage(
        facilities=selection.facility_ids if selection else (),
        start=span.start if span else None,
        end=span.end if span else None,
        metrics=(metric.name, *((cond.name,) if cond else ())),
        weather_requested=metric.source == m.WEATHER or efficiency or bool(cond and cond.source == m.WEATHER),
        irradiance_requested=m.uses_irradiance(metric) or efficiency or bool(cond and m.uses_irradiance(cond)),
        zero_days=sum(1 for row in daily.rows if number(row, COL_GENERATION) == 0),
        missing_days=daily.missing_days,
        unit_corrected_rows=sum(1 for row in daily.rows if str(row.get(COL_UNIT_FLAG, "")).strip().startswith("Y")),
        clipped=call.clipped,
        install_type_used=selection.install_type_used if selection else False,
        excluded_days=(*daily.excluded, *(judged.excluded if judged else ())),
        used_facilities=used_facility_ids(included, daily.rows) if metric.per_facility else (),
        day_counts=day_counts,
    )


def _facility(call: ToolCall, frames: Frames, metric: m.Metric, only: DaySelection | None) -> DailyValues:
    included = call.members.included if call.members else ()
    window, periods = call.window, frames.facility_periods
    picked = select_rows(frames.generation, included, window, periods)
    by_day = _rows_by_day(picked.rows)
    smp = read_series(frames.smp, COL_SMP, window) if metric is SETTLEMENT else None
    values: dict[str, float] = {}
    no_row: dict[str, tuple[str, ...]] = {}
    used: list[Row] = []
    counts: dict[str, int] = defaultdict(int)
    missing = 0
    for current in _days(window, only):
        day = current.isoformat()
        expected = _expected(included, periods, current)
        if not expected:
            continue  # 그날 데이터 기간 안에 있는 설비가 없다(설비 제외는 members가 알린다)
        present = by_day.get(day, {})
        if metric is UTILIZATION:
            here = [present[f] for f in expected if f in present]
            usable = [(row, util * 100) for row in here if (util := number(row, COL_UTILIZATION)) is not None]
            missing += len(expected) - len(here)  # 행이 없는 설비-일(이용률이 빈 행은 metric_missing으로 센다)
            counts["metric_missing"] += len(here) - len(usable)
            if usable:
                values[day] = sum(util for _, util in usable) / len(usable)
                used.extend(row for row, _ in usable)
            continue
        kwh = {f: value for f in expected if f in present and (value := number(present[f], COL_GENERATION)) is not None}
        missing += len(expected) - len(kwh)  # 행이 없는 설비-일 + 값이 빈 설비-일
        if not any(f in present for f in expected):
            counts["generation_missing"] += 1  # 대상 설비 행이 하나도 없는 날(0으로 채우지 않는다)
            continue
        if smp is None:
            values[day] = sum(kwh.values())  # 값이 빈 행은 0으로 들어간다(더하지 않음)
        elif (price := smp.values.get(day)) is None:
            counts["smp_missing"] += 1
            continue
        else:
            values[day] = sum(value * price for value in kwh.values())
        no_row[day] = tuple(f for f in expected if f not in present)
        used.extend(present[f] for f in kwh)
    value_column = COL_UTILIZATION if metric is UTILIZATION else COL_GENERATION
    evidence = [_generation_evidence(frames, filter_facilities(call), window, picked.rows, only, value_column)]
    if smp is not None:
        evidence.append(_series_evidence(frames.file_name(m.SMP), COL_SMP, smp, window, only))
    formula = _facility_formula(metric)
    return DailyValues(
        values, metric.unit or "", formula, tuple(used), _excluded(counts), tuple(evidence), missing, no_row
    )


def _series(call: ToolCall, frames: Frames, metric: m.Metric, only: DaySelection | None) -> DailyValues:
    weather = metric.source == m.WEATHER
    column = metric.column or ""
    series = read_series(frames.weather if weather else frames.smp, column, call.window)
    values: dict[str, float] = {}
    counts: dict[str, int] = defaultdict(int)
    for current in _days(call.window, only):
        day = current.isoformat()
        if day in series.values:
            values[day] = series.values[day]
        elif day not in series.days_with_row:
            counts["no_row"] += 1
        elif not metric.sparse:
            counts["metric_missing"] += 1  # 적설의 빈 날은 결측이 아니라 기록 없음이다
    evidence = (_series_evidence(frames.file_name(metric.source), column, series, call.window, only),)
    return DailyValues(values, metric.unit or "", f"{column} by {COL_DATE}", (), _excluded(counts), evidence)


def _efficiency(call: ToolCall, frames: Frames, metric: m.Metric, only: DaySelection | None) -> DailyValues:
    included = call.members.included if call.members else ()
    window, periods = call.window, frames.facility_periods
    per_capacity = metric.unit == PER_CAPACITY_UNIT
    picked = select_rows(frames.generation, included, window, periods)
    found = efficiency_days(picked.rows, frames.weather, included, periods, window, per_capacity, only and only.days)
    counts: dict[str, int] = {e.reason: e.days for e in found.excluded}
    values: dict[str, float] = {}
    for day in found.days:
        denominator = day.capacity_irradiance if per_capacity else day.irradiance
        if denominator:
            values[day.day] = day.generation / denominator
        else:  # 용량이 영이라 분모를 만들 수 없는 날(영으로 나누지 않는다)
            counts["capacity_missing"] = counts.get("capacity_missing", 0) + 1
    ranked = {(facility_id, day.day) for day in found.days if day.day in values for facility_id in day.by_facility}
    used = tuple(row for row in picked.rows if (row[COL_FACILITY_ID], row[COL_DATE]) in ranked)
    # 행이 없는 설비-일과 행은 있지만 발전량이 빈 설비-일을 함께 센다(발전량·정산과 같은 기준)
    generation = {(row[COL_FACILITY_ID], row[COL_DATE]): number(row, COL_GENERATION) for row in picked.rows}
    missing = sum(
        1
        for current in _days(window, only)
        for facility_id in _expected(included, periods, current)
        if generation.get((facility_id, current.isoformat())) is None
    )
    columns = (COL_CAPACITY,) if per_capacity else ()
    irradiance = read_series(frames.weather, m.IRRADIANCE_COLUMN, window)
    evidence = (
        _generation_evidence(frames, filter_facilities(call), window, picked.rows, only, COL_GENERATION, *columns),
        _series_evidence(frames.file_name(m.WEATHER), m.IRRADIANCE_COLUMN, irradiance, window, only),
    )
    formula = efficiency_formula(f"{metric.formula} by {COL_DATE}", per_capacity)
    no_row = {day.day: day.missing for day in found.days if day.day in values}  # 회신 ①: 있는 행만 더한 날
    return DailyValues(values, metric.unit or "", formula, used, _excluded(counts), evidence, missing, no_row)


def _facility_formula(metric: m.Metric) -> str:
    if metric is UTILIZATION:
        return f"mean({COL_UTILIZATION}) × 100 by {COL_DATE}(용량 가중 없음)"
    if metric is SETTLEMENT:
        return f"sum({COL_GENERATION} × {COL_SMP}) by {COL_DATE}"
    return f"sum({COL_GENERATION}) by {COL_DATE}"


def _generation_evidence(
    frames: Frames,
    facility_ids: Sequence[str],
    window: Period | None,
    rows: Sequence[Row],
    only: DaySelection | None,
    *value_columns: str,
) -> Evidence:
    """01 근거. 조건 만족일로 한정하면 filter에 그 문구를 덧붙이고 그 날의 행만 센다(값이 빈 행 포함).
    `facility_ids`는 `filter_facilities`(계산 대상 + 데이터가 없는 지명 설비)다."""
    columns = (COL_FACILITY_ID, COL_DATE, *value_columns, COL_UNIT_FLAG)
    text = filter_text(facility_ids, window)
    if only is None:
        return Evidence(frames.file_name(m.GENERATION), text, columns, len(rows))
    count = sum(1 for row in rows if row[COL_DATE] in only.days)
    return Evidence(frames.file_name(m.GENERATION), f"{text} and {only.text}", columns, count)


def _series_evidence(
    file_name: str, column: str, series: DaySeries, window: Period | None, only: DaySelection | None
) -> Evidence:
    """02·03 근거(날짜당 한 행). 조건 만족일로 한정하면 그 날 중 행이 있는 날만 센다."""
    if only is None:
        return series_evidence(file_name, column, series, window)
    count = len(series.days_with_row & only.days)
    return Evidence(file_name, f"{period_filter(window)} and {only.text}", (COL_DATE, column), count)


def _rows_by_day(rows: Sequence[Row]) -> dict[str, dict[str, Row]]:
    by_day: dict[str, dict[str, Row]] = defaultdict(dict)
    for row in rows:
        by_day[row[COL_DATE]][row[COL_FACILITY_ID]] = row
    return by_day


def _days(window: Period | None, only: DaySelection | None) -> Iterator[date]:
    """`window`의 후보 날(날짜 오름차순). `only`가 있으면 조건 만족일만."""
    if window is None:
        return
    for offset in range(window.days):
        current = window.start + timedelta(days=offset)
        if only is None or current.isoformat() in only.days:
            yield current


def _expected(included: Sequence[str], periods: Periods, current: date) -> list[str]:
    """그날 데이터 기간 안에 있는 설비(넣은 순서)."""
    return [f for f in included if f in periods and periods[f][0] <= current <= periods[f][1]]


def _excluded(counts: Mapping[str, int]) -> tuple[ExcludedDays, ...]:
    return tuple(ExcludedDays(reason, days) for reason, days in sorted(counts.items()) if days)
