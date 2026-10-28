"""`get_generation` — 기간 발전량 합계·설비별 합계 순위·일 평균.

계산 관례(제공 README_데이터사전): 기간 양끝 포함, 합계는 일별 값의 합, 0 행은 0으로 포함, 행이 없는 날은 보간하지 않음,
여러 설비의 일 평균은 날짜별 설비 합의 날짜 평균. 값은 단위 보정을 반영한 `발전량_kWh`를 그대로 쓴다.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import date

from .. import metrics as m
from ..common import Evidence, ToolResult, Usage, ValueRow
from ..csv_io import number
from ..declaration import FACILITY_IDS, PERIOD, PERIOD_REQUIRED, Tool, ToolCall, ToolSpec, enum, frozen
from ..facility_days import facility_coverage, filter_text, select_rows
from ..frames import COL_DATE, COL_FACILITY_ID, COL_GENERATION, COL_RAW_GENERATION, COL_UNIT_FLAG, Frames, Row

SPEC = ToolSpec(
    name="get_generation",
    description=(
        "기간 발전량(kWh) 합계, 설비별 합계 순위, 일 평균(날짜별 설비 합의 평균)을 계산한다. "
        "월별 값은 get_monthly_series, 날짜별 순위는 get_daily_ranking을 쓴다."
    ),
    properties=frozen(
        {
            **PERIOD,
            "facility_ids": FACILITY_IDS,
            "value_basis": enum(
                m.VALUE_BASES,
                "보정(기본): 2025-01-01~06-30 단위 보정을 반영한 값. 원본: 보정 전 원본 열과 보정값을 함께 보는 진단용",
                default=m.VALUE_BASES[0],
            ),
        }
    ),
    required=PERIOD_REQUIRED,
)

UNIT = "kWh"
F_TOTAL = f"sum({COL_GENERATION})"
F_FACILITY = f"sum({COL_GENERATION}) by {COL_FACILITY_ID}"
F_DAILY_MEAN = f"mean over {COL_DATE} of sum({COL_GENERATION}) by {COL_DATE}"
F_RAW_RATIO = f"sum({COL_RAW_GENERATION}) / sum({COL_GENERATION}) where {COL_UNIT_FLAG}=Y"
RAW_BASIS = m.VALUE_BASES[1]

Observed = Sequence[tuple[Row, float]]


def run(call: ToolCall, frames: Frames) -> ToolResult:
    members = call.members
    included = members.included if members else ()
    picked = select_rows(frames.generation, included, call.window, frames.facility_periods)
    observed = [(row, value) for row in picked.rows if (value := number(row, COL_GENERATION)) is not None]
    blank_rows = len(picked.rows) - len(observed)  # 값이 빈 행은 0으로 바꾸지 않고 결측으로 센다
    raw = call.args.get("value_basis") == RAW_BASIS
    columns = (COL_FACILITY_ID, COL_DATE, COL_GENERATION, *((COL_UNIT_FLAG, COL_RAW_GENERATION) if raw else ()))
    evidence = Evidence(frames.file_name(m.GENERATION), filter_text(included, call.window), columns, len(picked.rows))
    corrected = [(row, value) for row, value in observed if _is_corrected(row)]
    selection = call.selection
    span = call.window or call.period
    usage = Usage(
        facilities=selection.facility_ids if selection else (),
        start=span.start if span else None,
        end=span.end if span else None,
        metrics=(m.FACILITY_METRICS[0].name,),
        zero_days=sum(1 for _, value in observed if value == 0),
        missing_days=picked.missing_days + blank_rows,
        unit_corrected_rows=len(corrected),
        clipped=call.clipped,
        install_type_used=selection.install_type_used if selection else False,
    )
    notes = _notes(usage)
    if not observed:
        return ToolResult(SPEC.name, (), (evidence,), usage, facility_coverage(call, False), members, notes)
    bounds = (call.window.start, call.window.end) if call.window else (None, None)
    values = [_total(observed, bounds), *_by_facility(observed), _daily_mean(observed, bounds)]
    if raw:
        values.extend(_raw_ratio(corrected, bounds))
    return ToolResult(SPEC.name, tuple(values), (evidence,), usage, facility_coverage(call, True), members, notes)


def _is_corrected(row: Row) -> bool:
    return str(row.get(COL_UNIT_FLAG, "")).strip().upper().startswith("Y")


def _total(observed: Observed, bounds: tuple[date | None, date | None]) -> ValueRow:
    days = {row[COL_DATE] for row, _ in observed}
    total = sum(value for _, value in observed)
    return ValueRow("기간 합계", total, UNIT, F_TOTAL, None, *bounds, None, len(days))


def _by_facility(observed: Observed) -> list[ValueRow]:
    """설비별 합계 내림차순. 같으면 설비ID 오름차순."""
    totals: dict[str, float] = defaultdict(float)
    days: dict[str, set[str]] = defaultdict(set)
    for row, value in observed:
        totals[row[COL_FACILITY_ID]] += value
        days[row[COL_FACILITY_ID]].add(row[COL_DATE])
    ordered = sorted(totals.items(), key=lambda item: (-item[1], item[0]))
    return [
        ValueRow(facility_id, total, UNIT, F_FACILITY, facility_id, rank=rank, observed_days=len(days[facility_id]))
        for rank, (facility_id, total) in enumerate(ordered, 1)
    ]


def _daily_mean(observed: Observed, bounds: tuple[date | None, date | None]) -> ValueRow:
    """날짜별 설비 합의 날짜 평균. 값이 있는 행이 하나라도 있는 날만 센다(행 없는 날을 0으로 채우지 않음)."""
    per_day: dict[str, float] = defaultdict(float)
    for row, value in observed:
        per_day[row[COL_DATE]] += value
    mean = sum(per_day.values()) / len(per_day)
    return ValueRow("일 평균", mean, UNIT, F_DAILY_MEAN, None, *bounds, None, len(per_day))


def _raw_ratio(corrected: Observed, bounds: tuple[date | None, date | None]) -> list[ValueRow]:
    """진단용: 보정 행의 원본÷보정 배율. 원본 합계는 단위가 섞여(보정 구간은 Wh) 06 단위로 낼 수 없어 내지 않는다."""
    corrected_total = sum(value for _, value in corrected)
    if not corrected or corrected_total == 0:
        return []
    raw_values = [number(row, COL_RAW_GENERATION) for row, _ in corrected]
    if any(value is None for value in raw_values):
        return []  # 원본 값이 빈 보정 행이 있으면 배율을 만들지 않는다(추정하지 않음)
    days = {row[COL_DATE] for row, _ in corrected}
    ratio = sum(raw_values) / corrected_total
    return [ValueRow("원본÷보정 배율(진단용)", ratio, "배", F_RAW_RATIO, None, *bounds, None, len(days))]


def _notes(usage: Usage) -> tuple[str, ...]:
    notes = []
    if usage.unit_corrected_rows:
        notes.append("2025-01-01~06-30 행은 원본을 1,000으로 나눈 보정값이다")
    if usage.zero_days:
        notes.append("발전량 0 행을 0으로 포함했다(원인 불명)")
    if usage.missing_days:
        notes.append("설비 데이터 기간 안에 행이 없는 날이 있다(보간하지 않음)")
    if usage.clipped:
        notes.append("요청 기간을 제공 데이터 기간(2023-11-01~2026-08-31)으로 잘랐다")
    return tuple(notes)


TOOL = Tool(SPEC, run)
