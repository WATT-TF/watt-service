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
F_RAW_RATIO = f"sum({COL_RAW_GENERATION}) / sum({COL_GENERATION}) where trim({COL_UNIT_FLAG}) LIKE 'Y%'"
RAW_BASIS = m.VALUE_BASES[1]
RAW_FAILED = ("raw_missing", "zero_denominator")  # 원본 진단을 요청했지만 배율을 만들지 못한 경우

Observed = Sequence[tuple[Row, float]]
Bounds = tuple[date | None, date | None]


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
    bounds: Bounds = (call.window.start, call.window.end) if call.window else (None, None)
    raw_check, diagnostics = _raw_diagnosis(corrected, bounds) if raw else (None, ())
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
        raw_check=raw_check,
    )
    notes = _notes(usage)
    if not observed:
        return ToolResult(SPEC.name, (), (evidence,), usage, facility_coverage(call, False), members, notes)
    values = (_total(observed, bounds), *_by_facility(observed), _daily_mean(observed, bounds))
    # 원본 진단을 요청했는데 배율을 만들지 못했으면 요청의 일부를 답할 수 없으므로 partial
    coverage = "partial" if raw_check in RAW_FAILED else facility_coverage(call, True)
    return ToolResult(SPEC.name, values, (evidence,), usage, coverage, members, notes, diagnostics)


def _is_corrected(row: Row) -> bool:
    """단위 보정 행. 제공 값은 `Y(÷1000)`이다(앞뒤 공백 제거 후 Y로 시작, F_RAW_RATIO의 조건과 같다)."""
    return str(row.get(COL_UNIT_FLAG, "")).strip().startswith("Y")


def _total(observed: Observed, bounds: Bounds) -> ValueRow:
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


def _daily_mean(observed: Observed, bounds: Bounds) -> ValueRow:
    """날짜별 설비 합의 날짜 평균. 값이 있는 행이 하나라도 있는 날만 센다(행 없는 날을 0으로 채우지 않음)."""
    per_day: dict[str, float] = defaultdict(float)
    for row, value in observed:
        per_day[row[COL_DATE]] += value
    mean = sum(per_day.values()) / len(per_day)
    return ValueRow("일 평균", mean, UNIT, F_DAILY_MEAN, None, *bounds, None, len(per_day))


def _raw_diagnosis(corrected: Observed, bounds: Bounds) -> tuple[str, tuple[ValueRow, ...]]:
    """원본 대 보정 진단: (결과 코드, 진단 값). 코드는 `common.RAW_CHECKS`.

    원본 합계는 내지 않는다. 보정 구간 원본은 Wh로 추정되는 값이라 kWh 행과 섞으면 06 단위로 표현할 수 없다.
    대신 보정 행의 원본÷보정 배율을 진단 값(`diagnostics`, figures 후보 아님)으로 준다. 값을 추정해 채우지 않는다.
    """
    if not corrected:
        return "not_applicable", ()
    raw_values = [number(row, COL_RAW_GENERATION) for row, _ in corrected]
    if any(value is None for value in raw_values):
        return "raw_missing", ()
    corrected_total = sum(value for _, value in corrected)
    if corrected_total == 0:
        return "zero_denominator", ()
    days = {row[COL_DATE] for row, _ in corrected}
    ratio = sum(v for v in raw_values if v is not None) / corrected_total
    return "ok", (ValueRow("원본÷보정 배율", ratio, "배", F_RAW_RATIO, None, *bounds, None, len(days)),)


_RAW_NOTES = {
    "not_applicable": "요청 범위에 단위 보정 행이 없어 원본÷보정 배율을 만들지 않았다",
    "raw_missing": "단위 보정 행 중 원본 값이 빈 행이 있어 원본÷보정 배율을 만들지 않았다",
    "zero_denominator": "단위 보정 행의 보정값 합이 영이라 원본÷보정 배율을 정의할 수 없다",
}


def _notes(usage: Usage) -> tuple[str, ...]:
    """숫자 없는 문장만 쓴다. 요약이 notes를 옮겨도 숫자 추적(요약 숫자 ⊂ figures)이 끊기지 않게 한다."""
    notes = []
    if usage.unit_corrected_rows:
        notes.append("단위 보정 구간 행은 원본(Wh로 추정)을 kWh로 환산한 보정값이다")
    if usage.zero_days:
        notes.append("발전량이 영으로 기록된 행을 결측으로 보지 않고 포함했다(원인 불명)")
    if usage.missing_days:
        notes.append("발전량 값이 비었거나 행이 없는 설비-일이 있다(보간하지 않음)")
    if usage.clipped:
        notes.append("요청 기간을 제공 데이터 기간으로 잘랐다")
    if usage.raw_check in _RAW_NOTES:
        notes.append(_RAW_NOTES[usage.raw_check])
    return tuple(notes)


TOOL = Tool(SPEC, run)
