"""`list_facilities` — 설비 목록·본부·설치유형·용량(기간별)·데이터 기간.

설비 정보는 `ToolResult.facilities`, 숫자(용량·일수)는 `values`에 담는다.
짧은 이력 여부는 설비 ID가 아니라 데이터 기간(01에 행이 있는 첫날·마지막 날)으로 판정한다.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from itertools import groupby

from .. import metrics as m
from ..common import Evidence, Excluded, Members, ToolResult, Usage, ValueRow
from ..csv_io import number
from ..declaration import Tool, ToolCall, ToolSpec, enum, frozen
from ..frames import (
    COL_CAPACITY,
    COL_DATE,
    COL_FACILITY_ID,
    COL_GENERATION,
    COL_HEADQUARTERS,
    COL_INSTALL_TYPE,
    COL_NAME,
    Frames,
    Row,
)
from ..records import FacilityRecord
from ..selection import FacilityInfo, is_short_history

SPEC = ToolSpec(
    name="list_facilities",
    description=(
        "설비의 ID·원본명·발전본부·설치유형(추정)·용량(기간별)·데이터 시작일·종료일을 조회한다. "
        "짧은 이력 설비 여부는 데이터 시작일로 판단한다."
    ),
    properties=frozen({"headquarters": enum(m.HEADQUARTERS, "발전본부로 묶어 조회. 생략하면 전체")}),
)

Span = tuple[date, date] | None
F_CAPACITY = f"{COL_CAPACITY} (같은 값이 이어지는 {COL_DATE} 구간별)"
F_DAYS = f"count(distinct {COL_DATE})"
F_ZERO = f"count({COL_GENERATION} = 0)"
F_ABSENT = f"데이터 기간 일수 - count(distinct {COL_DATE})"
# notes는 숫자를 쓰지 않는다(요약에 옮겨져도 숫자 추적이 끊기지 않게)
NOTE_TYPE = "설치유형은 마스터의 추정 분류다"
NOTE_SHORT = "데이터 기간이 제공 데이터 기간 전체보다 짧은 설비가 있다"


def run(call: ToolCall, frames: Frames) -> ToolResult:
    headquarters = call.args.get("headquarters")
    listed = [f for f in frames.facilities if headquarters in (None, f.headquarters)]
    ids = {f.facility_id for f in listed}
    rows = sorted(
        (r for r in frames.generation if r.get(COL_FACILITY_ID) in ids),
        key=lambda r: (r[COL_FACILITY_ID], r[COL_DATE]),
    )
    by_facility = {fid: list(group) for fid, group in groupby(rows, key=lambda r: r[COL_FACILITY_ID])}
    periods = frames.facility_periods
    records, values = [], []
    for info in listed:
        span = periods.get(info.facility_id)
        records.append(_record(info, span))
        values.extend(_facility_values(info.facility_id, by_facility.get(info.facility_id, []), span))
    starts = [r.data_start for r in records if r.data_start]
    ends = [r.data_end for r in records if r.data_end]
    usage = Usage(
        facilities=tuple(f.facility_id for f in listed),
        start=min(starts) if starts else None,
        end=max(ends) if ends else None,
        metrics=(),
        used_facilities=tuple(f.facility_id for f in listed),  # 답에 설비 정보로 제시되는 설비(목록 전체)
    )
    evidence = (
        Evidence(
            frames.file_name(m.MASTER),
            f"발전본부 = {headquarters}" if headquarters else "전체 설비",
            (COL_FACILITY_ID, COL_NAME, COL_HEADQUARTERS, COL_INSTALL_TYPE),
            len(listed),
        ),
        Evidence(
            frames.file_name(m.GENERATION),
            f"설비ID in [{', '.join(f.facility_id for f in listed)}]",
            (COL_FACILITY_ID, COL_DATE, COL_CAPACITY, COL_GENERATION),
            len(rows),
        ),
    )
    notes = (NOTE_TYPE, *((NOTE_SHORT,) if any(r.short_history for r in records) else ()))
    # 01에 행이 없는 설비는 숫자를 낼 수 없으므로 members.excluded로 알리고 partial(값이 하나도 없으면 none)
    with_values = {v.facility_id for v in values}
    members = Members(
        tuple(f.facility_id for f in listed if f.facility_id in with_values),
        tuple(Excluded(f.facility_id, "no_data_in_period") for f in listed if f.facility_id not in with_values),
    )
    coverage = "none" if not values else "partial" if members.excluded else "full"
    return ToolResult(SPEC.name, tuple(values), evidence, usage, coverage, members, notes, facilities=tuple(records))


def _record(info: FacilityInfo, span: Span) -> FacilityRecord:
    """데이터 기간이 공통 지원 범위 전체를 덮지 않으면 짧은 이력(행이 없는 설비도 짧은 이력)."""
    short = is_short_history(span)
    first, last = span if span else (None, None)
    return FacilityRecord(info.facility_id, info.name, info.headquarters, info.install_type, first, last, short)


# 숫자는 모두 01에서 센다 → 근거 두 줄(00 마스터, 01) 중 01 줄을 가리킨다(values[].evidence)
GENERATION_EVIDENCE = 1


def _facility_values(facility_id: str, rows: Sequence[Row], span: Span) -> list[ValueRow]:
    """설비 하나의 숫자: 용량(값이 같은 구간마다), 데이터 일수, 발전량이 영인 날 수, 데이터 기간 안 행 없는 날 수."""
    if not rows or span is None:
        return []
    values = []
    for capacity, segment in groupby(rows, key=lambda r: number(r, COL_CAPACITY)):
        part = list(segment)
        first, last = date.fromisoformat(part[0][COL_DATE]), date.fromisoformat(part[-1][COL_DATE])
        days = len({r[COL_DATE] for r in part})
        values.append(
            ValueRow(
                f"{facility_id} 설비용량",
                capacity,
                "kW",
                F_CAPACITY,
                facility_id,
                first,
                last,
                None,
                days,
                GENERATION_EVIDENCE,
            )
        )
    days = len({r[COL_DATE] for r in rows})
    zero = sum(1 for r in rows if number(r, COL_GENERATION) == 0)
    absent = (span[1] - span[0]).days + 1 - days
    for label, value, formula in (
        ("데이터 일수", days, F_DAYS),
        ("발전량이 영인 날 수", zero, F_ZERO),
        ("데이터 기간 안 행 없는 날 수", absent, F_ABSENT),
    ):
        row = ValueRow(
            f"{facility_id} {label}", float(value), "일", formula, facility_id, *span, evidence=GENERATION_EVIDENCE
        )
        values.append(row)
    return values


TOOL = Tool(SPEC, run)
