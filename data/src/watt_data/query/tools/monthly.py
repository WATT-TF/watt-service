"""`get_monthly_series` — 항목의 월별 값 전부(개수를 자르지 않음)와 최고·최저 월, 여러 달이면 기간 전체 값.

계산 관례(제공 README_데이터사전):
- 설비 항목은 집계가 고정이다. 발전량·추정정산액은 월 합계, 이용률은 그달 설비-일 행의 단순평균 × 100(용량 가중 없음).
- 추정정산액은 일별 발전량 × 같은 날 주간평균 SMP를 월로 더한다(월 합계끼리 곱하지 않는다).
- 기상·SMP는 02·03에서 날짜당 한 값으로 읽어 월로 묶는다(설비 수만큼 중복하지 않음). 집계를 생략하면 지표별 기본값.
- 값이 없는 월은 행을 만들지 않는다(0으로 채우지 않음). 기록된 0은 값이다. 적설은 관측된 날만 값이 있어
  기록 없는 월은 행이 없고 그 사실을 숫자 없는 note로 알린다.

반환 형식(판정기 계약): 월 행 라벨은 `YYYY-MM`(월당 한 행), 최고·최저 월은 별도 라벨, 행 기간은 실제 계산 범위,
`observed_days` = 그달 값이 있는 날 수. 최고·최저가 같으면 가장 이른 월을 고른다.
값이 있는 달이 둘 이상이면 맨 뒤에 기간 전체 행을 더한다(DEC-20261102-01). 월 값을 다시 묶지 않고 같은 값 전부를 집계하므로
이용률 평균은 월 평균의 평균이 아니다. 대표 값·기여 분석은 이 행을 쓰지 않는다.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from .. import metrics as m
from ..common import Evidence, ExcludedDays, ToolError, ToolResult, Usage, ValueRow
from ..csv_io import number
from ..date_series import excluded_days, period_filter, read_series, series_coverage, series_notes
from ..declaration import AGGREGATION, FACILITY_IDS, PERIOD, PERIOD_REQUIRED, Tool, ToolCall, ToolSpec, enum, frozen
from ..facility_days import (
    facility_coverage,
    facility_notes,
    filter_facilities,
    filter_text,
    select_rows,
    used_facility_ids,
)
from ..frames import COL_DATE, COL_FACILITY_ID, COL_GENERATION, COL_UNIT_FLAG, Frames
from ..selection import Period
from .capacity import COL_UTILIZATION, NOTE_SIMPLE, NOTE_UTIL_BLANK
from .settlement import COL_SMP, NOTE_ESTIMATE, NOTE_SMP_MISSING

SPEC = ToolSpec(
    name="get_monthly_series",
    description=(
        "항목의 월별 값 전부(개수를 자르지 않음)와 최고·최저 월을 구한다. "
        "발전량·추정정산액은 월 합계, 이용률은 월 평균이다."
    ),
    properties=frozen(
        {
            "metric": enum(m.names(m.OUTPUT_METRICS), "월별로 볼 항목"),
            **PERIOD,
            "facility_ids": FACILITY_IDS,
            "aggregation": {**AGGREGATION, "description": "기상·SMP의 월 집계 방법(설비 항목은 고정)"},
        }
    ),
    required=("metric", *PERIOD_REQUIRED),
)

GENERATION, UTILIZATION, SETTLEMENT = m.FACILITY_METRICS
# 설비 항목의 고정 집계. 다른 값이 오면 의미가 바뀌므로 조용히 무시하지 않고 입력 오류로 돌려준다
FIXED = {GENERATION.name: "sum", UTILIZATION.name: "mean", SETTLEMENT.name: "sum"}
# 기상·SMP 집계 생략 시 기본값: 양(일사·일조·강수)은 합계, 적설(그날 최대 깊이)은 최댓값, 나머지는 평균.
# 명시한 집계는 그대로 쓴다(get_weather처럼 4가지 모두 허용)
SUM_UNITS, MAX_UNITS = frozenset({"MJ/m2", "hr", "mm"}), frozenset({"cm"})
LABEL_HIGH, LABEL_LOW = "최고 월", "최저 월"
PERIOD_LABELS = {"sum": "기간 합계", "mean": "기간 평균", "max": "기간 최댓값", "min": "기간 최솟값"}
NOTE_TIE = "같은 값인 달이 여럿이면 가장 이른 달을 골랐다"
NOTE_NO_RECORD = "관측된 날만 값이 있는 항목이라 기록이 없는 달은 행을 만들지 않았다(영으로 채우지 않음)"

Pairs = list[tuple[str, float]]  # (일자, 값)


def run(call: ToolCall, frames: Frames) -> ToolResult | ToolError:
    metric = m.METRICS[call.args["metric"]]
    given = call.args.get("aggregation")
    if metric.name in FIXED:
        if given not in (None, FIXED[metric.name]):
            message = f"{metric.name}의 월 집계는 고정(aggregation={FIXED[metric.name]})이다"
            return ToolError("bad_arguments", message, "aggregation", (FIXED[metric.name],))
        return _facility(call, frames, metric)
    return _series(call, frames, metric, given or default_aggregation(metric))


def default_aggregation(metric: m.Metric) -> str:
    """기상·SMP의 집계 생략 시 기본값."""
    return "sum" if metric.unit in SUM_UNITS else "max" if metric.unit in MAX_UNITS else "mean"


def _facility(call: ToolCall, frames: Frames, metric: m.Metric) -> ToolResult:
    members = call.members
    included = members.included if members else ()
    picked = select_rows(frames.generation, included, call.window, frames.facility_periods)
    observed = [(r, kwh) for r in picked.rows if (kwh := number(r, COL_GENERATION)) is not None]
    blank_generation = len(picked.rows) - len(observed)
    extra: tuple[ExcludedDays, ...] = ()
    evidence = [_gen_evidence(call, frames, metric, len(picked.rows))]
    notes: list[str] = []
    if metric is UTILIZATION:
        used = [(r, v * 100) for r in picked.rows if (v := number(r, COL_UTILIZATION)) is not None]
        blank = len(picked.rows) - len(used)  # 이용률만 빈 설비-일(발전량 결측과 섞지 않는다)
        extra = (ExcludedDays("metric_missing", blank),) if blank else ()
        notes = [NOTE_SIMPLE, *((NOTE_UTIL_BLANK,) if blank else ())]
        missing = picked.missing_days
    elif metric is SETTLEMENT:
        smp = [r for r in frames.smp if _in(call.window, r.get(COL_DATE, ""))]
        price = {r[COL_DATE]: number(r, COL_SMP) for r in smp}
        used = [(r, kwh * p) for r, kwh in observed if (p := price.get(r[COL_DATE])) is not None]
        no_price = len({r[COL_DATE] for r, _ in observed} - {r[COL_DATE] for r, _ in used})
        extra = (ExcludedDays("smp_missing", no_price),) if no_price else ()
        notes = [NOTE_ESTIMATE, *((NOTE_SMP_MISSING,) if no_price else ())]
        evidence.append(Evidence(frames.file_name(m.SMP), period_filter(call.window), (COL_DATE, COL_SMP), len(smp)))
        missing = picked.missing_days + blank_generation
    else:
        used, missing = observed, picked.missing_days + blank_generation
    selection = call.selection
    span = call.window or call.period
    usage = Usage(
        facilities=selection.facility_ids if selection else (),
        start=span.start if span else None,
        end=span.end if span else None,
        metrics=(metric.name,),
        zero_days=sum(1 for r, _ in used if number(r, COL_GENERATION) == 0),
        missing_days=missing,
        unit_corrected_rows=sum(1 for r, _ in used if str(r.get(COL_UNIT_FLAG, "")).strip().startswith("Y")),
        clipped=call.clipped,
        install_type_used=selection.install_type_used if selection else False,
        excluded_days=extra,
        used_facilities=used_facility_ids(included, (r for r, _ in used)),
    )
    by_month: dict[str, Pairs] = defaultdict(list)
    for row, value in used:
        by_month[row[COL_DATE][:7]].append((row[COL_DATE], value))
    how = FIXED[metric.name]
    rows, tie = _month_rows(by_month, how, metric.unit or "", _formula(metric, how), call.window)
    notes = [*notes, *facility_notes(usage), *((NOTE_TIE,) if tie else ())]
    coverage = "partial" if rows and extra else facility_coverage(call, bool(rows))
    return ToolResult(SPEC.name, rows, tuple(evidence), usage, coverage, members, tuple(notes))


def _series(call: ToolCall, frames: Frames, metric: m.Metric, how: str) -> ToolResult:
    weather = metric.source == m.WEATHER
    column = metric.column or ""
    series = read_series(frames.weather if weather else frames.smp, column, call.window)
    span = call.window or call.period
    usage = Usage(
        facilities=(),
        start=span.start if span else None,
        end=span.end if span else None,
        metrics=(metric.name,),
        weather_requested=weather,
        irradiance_requested=m.uses_irradiance(metric),
        clipped=call.clipped,
        excluded_days=excluded_days(series),
        used_facilities=(),  # 날짜당 값 하나(설비 값이 아님)
    )
    by_month: dict[str, Pairs] = defaultdict(list)
    for day, value in series.values.items():
        by_month[day[:7]].append((day, value))
    rows, tie = _month_rows(by_month, how, metric.unit or "", _formula(metric, how), call.window)
    no_record = metric.sparse and series.rows_read > 0 and len(by_month) < len(_months(call.window))
    # series_notes의 동률 문구는 '날짜' 기준이라 끄고, 월 동률은 NOTE_TIE로 알린다
    notes = (
        *series_notes(series, call.clipped, False),
        *((NOTE_TIE,) if tie else ()),
        *((NOTE_NO_RECORD,) if no_record else ()),
    )
    file_name = frames.file_name(m.WEATHER if weather else m.SMP)
    evidence = (Evidence(file_name, period_filter(call.window), (COL_DATE, column), series.rows_read),)
    return ToolResult(SPEC.name, rows, evidence, usage, series_coverage(series, call.clipped), None, notes)


def _month_rows(
    by_month: dict[str, Pairs], how: str, unit: str, formula: str, window: Period | None
) -> tuple[tuple[ValueRow, ...], bool]:
    """월 행(월 오름차순, 값이 있는 월만)과 최고·최저 월 행. 두 번째 값은 극값 동률 여부."""
    if window is None or not by_month:
        return (), False
    months = []
    for key in sorted(by_month):
        pairs = by_month[key]  # 설비 항목은 같은 날 여러 설비 행이 있다(날짜로 묶지 않고 값 전부를 집계)
        first, last = _month_bounds(key)
        start, end = max(first, window.start), min(last, window.end)
        days = len({day for day, _ in pairs})  # 값이 있는 날 수(설비-일 수가 아님)
        months.append(
            ValueRow(key, _aggregate([v for _, v in pairs], how), unit, formula, None, start, end, None, days)
        )
    values = [r.value for r in months]
    high = next(r for r in months if r.value == max(values))  # 같으면 가장 이른 월
    low = next(r for r in months if r.value == min(values))
    tie = values.count(high.value) > 1 or values.count(low.value) > 1
    extremes = tuple(
        ValueRow(label, r.value, unit, formula, None, r.period_start, r.period_end, None, r.observed_days)
        for label, r in ((LABEL_HIGH, high), (LABEL_LOW, low))
    )
    return (*months, *extremes, *_period_rows(months, by_month, how, unit, formula)), tie


def _period_rows(
    months: list[ValueRow], by_month: dict[str, Pairs], how: str, unit: str, formula: str
) -> tuple[ValueRow, ...]:
    """값이 있는 달이 둘 이상일 때 기간 전체 행(한 달이면 그 달 행과 같다). 범위는 값이 있는 첫 달~끝 달."""
    if len(months) < 2:
        return ()
    values = [v for pairs in by_month.values() for _, v in pairs]
    days = sum(r.observed_days or 0 for r in months)
    label, whole = PERIOD_LABELS[how], formula.replace(" by 월", "")
    start, end = months[0].period_start, months[-1].period_end
    return (ValueRow(label, _aggregate(values, how), unit, whole, None, start, end, None, days),)


def _aggregate(values: list[float], how: str) -> float:
    if how == "sum":
        return sum(values)
    if how == "mean":
        return sum(values) / len(values)
    if how == "max":
        return max(values)
    if how == "min":
        return min(values)
    raise ValueError(f"지원하지 않는 집계: {how}")


def _formula(metric: m.Metric, how: str) -> str:
    if metric is GENERATION:
        return f"sum({COL_GENERATION}) by 월"
    if metric is UTILIZATION:
        return f"mean({COL_UTILIZATION}) × 100 over 설비-일 행 by 월(용량 가중 없음)"
    if metric is SETTLEMENT:
        return f"sum({COL_GENERATION} × {COL_SMP}) on 같은 {COL_DATE} by 월"
    return f"{how}({metric.column}) over {COL_DATE} by 월"


def _gen_evidence(call: ToolCall, frames: Frames, metric: m.Metric, row_count: int) -> Evidence:
    value_column = COL_UTILIZATION if metric is UTILIZATION else COL_GENERATION
    columns = (COL_FACILITY_ID, COL_DATE, value_column, COL_UNIT_FLAG)
    return Evidence(
        frames.file_name(m.GENERATION), filter_text(filter_facilities(call), call.window), columns, row_count
    )


def _month_bounds(key: str) -> tuple[date, date]:
    first = date.fromisoformat(f"{key}-01")
    nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    return first, nxt - timedelta(days=1)


def _months(window: Period | None) -> list[str]:
    if window is None:
        return []
    keys, year, month = [], window.start.year, window.start.month
    while (year, month) <= (window.end.year, window.end.month):
        keys.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return keys


def _in(window: Period | None, day: str) -> bool:
    return window is not None and window.start.isoformat() <= day <= window.end.isoformat()


TOOL = Tool(SPEC, run)
