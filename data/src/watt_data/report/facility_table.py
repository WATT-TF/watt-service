"""설비별 표(facility_table) — 주간·월간 공용.

용량은 종료일 이하 마지막 기록값과 기록일(v2 2-6), 이용률은 설비-일 단순평균, 0 기록과 행 누락은 따로 센다.
증감은 비교 기간 발전량 대비. 비교 기간을 쓸 수 없으면 None, 그 설비가 비교 기간에 첫 기록 전이면 "비교 불가".
"""

from __future__ import annotations

from collections.abc import Sequence

from . import display as dp
from .facilities import FacilityState, GenIndex, facility_period
from .period import Window


def facility_rows(
    index: GenIndex, states: Sequence[FacilityState], window: Window, compare: Window | None, compare_label: str
) -> list[dict]:
    rows = []
    for s in states:
        fp = facility_period(index, s, window)
        if compare is None:
            change = None
        elif s.first_day > compare.end:
            change = dp.not_comparable("%", f"{compare_label}에는 첫 기록 전")
        else:
            change = dp.change_pct(fp.generation_kwh, facility_period(index, s, compare).generation_kwh)
        rows.append(
            {
                "facility_id": s.facility_id,
                "name": s.name,
                "hq": s.hq,
                "capacity": dp.kw(s.capacity_kw),
                "capacity_record_date": s.capacity_day.isoformat(),
                "generation": dp.mwh(fp.generation_kwh),
                "capacity_factor": dp.pct(fp.capacity_factor_pct, "기간 안 기록 없음"),
                "days_recorded": len(fp.rows),
                "days_expected": len(fp.expected),
                "zero_days": len(fp.zero_rows),
                "missing_days": len(fp.missing),
                "change": change,
            }
        )
    return rows
