"""`get_settlement` — 기간 추정 정산액(일별 발전량 × 같은 일자 주간평균 SMP의 합).

계산 관례(제공 README_데이터사전): 정산액 합계는 일별 값의 합이다. "월 발전량 × 월 평균 SMP"로 계산하지 않는다.
SMP 값이 없는 날은 0원으로 치지 않고 빼서 그 일수를 남긴다. 발전량 결측도 0으로 바꾸지 않는다.
04 `추정정산액_원`은 같은 값을 행마다 정수로 반올림한 열이라, 반올림 전 값을 쓰려고 01·03에서 직접 계산한다.
실제 정산액이 아닌 근사치다(항상 `ESTIMATED_SETTLEMENT` 대상).
"""

from __future__ import annotations

from collections.abc import Sequence

from .. import metrics as m
from ..common import Evidence, ExcludedDays, ToolResult, Usage, ValueRow
from ..csv_io import number
from ..date_series import period_filter
from ..declaration import FACILITY_IDS, PERIOD, PERIOD_REQUIRED, Tool, ToolCall, ToolSpec, frozen
from ..facility_days import (
    facility_coverage,
    facility_notes,
    filter_facilities,
    filter_text,
    rank_by_facility,
    select_rows,
    used_facility_ids,
)
from ..frames import COL_DATE, COL_FACILITY_ID, COL_GENERATION, COL_UNIT_FLAG, Frames, Row
from ..selection import Period

SPEC = ToolSpec(
    name="get_settlement",
    description=(
        "기간 추정 정산액(원) 합계를 계산한다. 일별 발전량 × 일별 주간평균 SMP(07~18시)의 합이며 "
        "실제 정산액이 아닌 근사치다."
    ),
    properties=frozen({**PERIOD, "facility_ids": FACILITY_IDS}),
    required=PERIOD_REQUIRED,
)

UNIT = "원"
COL_SMP = m.SMP_METRIC.column or ""
F_TOTAL = f"sum({COL_GENERATION} × {COL_SMP}) on 같은 {COL_DATE}"
F_FACILITY = f"{F_TOTAL} by {COL_FACILITY_ID}"
# notes는 숫자를 쓰지 않는다(요약에 옮겨져도 숫자 추적이 끊기지 않게). 기간·일수는 usage에 있다
NOTE_ESTIMATE = "추정정산액은 일별 발전량 × 그날 주간평균 SMP의 합으로 낸 근사치이며 실제 정산액이 아니다"
NOTE_SMP_MISSING = "SMP 값이 없는 날은 정산액을 채우지 않고 계산에서 뺐다"

Priced = Sequence[tuple[Row, float]]


def run(call: ToolCall, frames: Frames) -> ToolResult:
    members = call.members
    included = members.included if members else ()
    picked = select_rows(frames.generation, included, call.window, frames.facility_periods)
    observed = [(row, kwh) for row in picked.rows if (kwh := number(row, COL_GENERATION)) is not None]
    blank_rows = len(picked.rows) - len(observed)  # 발전량 값이 빈 행은 0으로 바꾸지 않고 결측으로 센다
    smp_rows = _smp_rows(frames.smp, call.window)
    price = {row[COL_DATE]: number(row, COL_SMP) for row in smp_rows}
    used = [(row, kwh, p) for row, kwh in observed if (p := price.get(row[COL_DATE])) is not None]
    priced: Priced = [(row, kwh * p) for row, kwh, p in used]
    no_price = len({row[COL_DATE] for row, _ in observed} - {row[COL_DATE] for row, _ in priced})
    selection = call.selection
    span = call.window or call.period
    usage = Usage(
        facilities=selection.facility_ids if selection else (),
        start=span.start if span else None,
        end=span.end if span else None,
        metrics=(m.FACILITY_METRICS[2].name,),
        zero_days=sum(1 for _, kwh, _ in used if kwh == 0),
        missing_days=picked.missing_days + blank_rows,
        unit_corrected_rows=sum(1 for row, _, _ in used if str(row.get(COL_UNIT_FLAG, "")).strip().startswith("Y")),
        clipped=call.clipped,
        install_type_used=selection.install_type_used if selection else False,
        excluded_days=(ExcludedDays("smp_missing", no_price),) if no_price else (),
        used_facilities=used_facility_ids(included, (row for row, _ in priced)),
    )
    notes = (NOTE_ESTIMATE, *facility_notes(usage), *((NOTE_SMP_MISSING,) if no_price else ()))
    evidence = (
        Evidence(
            frames.file_name(m.GENERATION),
            filter_text(filter_facilities(call), call.window),
            (COL_FACILITY_ID, COL_DATE, COL_GENERATION),
            len(picked.rows),
        ),
        Evidence(frames.file_name(m.SMP), period_filter(call.window), (COL_DATE, COL_SMP), len(smp_rows)),
    )
    if not priced:
        return ToolResult(SPEC.name, (), evidence, usage, facility_coverage(call, False), members, notes)
    values = (_total(priced, call.window), *rank_by_facility(priced, UNIT, F_FACILITY))
    # SMP가 없어 뺀 날이 있으면 합계가 기간 전체를 덮지 못하므로 partial(발전량 결측은 caveat로 알린다)
    coverage = "partial" if no_price else facility_coverage(call, True)
    return ToolResult(SPEC.name, values, evidence, usage, coverage, members, notes)


def _smp_rows(rows: Sequence[Row], window: Period | None) -> list[Row]:
    if window is None:
        return []
    lo, hi = window.start.isoformat(), window.end.isoformat()
    return [row for row in rows if lo <= row.get(COL_DATE, "") <= hi]


def _total(priced: Priced, window: Period | None) -> ValueRow:
    """기간 합계. `observed_days` = 발전량과 SMP가 모두 있어 계산에 쓴 날 수."""
    days = {row[COL_DATE] for row, _ in priced}
    bounds = (window.start, window.end) if window else (None, None)
    return ValueRow("기간 합계", sum(amount for _, amount in priced), UNIT, F_TOTAL, None, *bounds, None, len(days))


TOOL = Tool(SPEC, run)
