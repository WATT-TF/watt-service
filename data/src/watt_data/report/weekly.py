"""주간 본문의 숫자 칸 — 요약 지표(kpis)·일별(daily)·설비별(facility_table)·SMP·확인사항(checks).

비교는 전주 하나다(v2 2-4). 설비 구성이 다르면(전주에 첫 기록이 없던 설비가 있으면) 전주에도 기록이 있는
공통 설비로만 비교하고, 새 설비를 과거에 0으로 채워 증감률을 만들지 않는다. 비교할 수 없으면 사유를 둔다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from . import display as dp
from .aggregate import Totals, smp_mean, totals
from .facilities import FacilityState, GenIndex, eligible_on
from .kpi import CAPACITY_FACTOR, DAILY_MEAN, GENERATION, SETTLEMENT_WEEKLY, compare_entry
from .period import SAME_WEEKDAY_OUTSIDE, Comparison, Window, same_weekday_before
from .weather import irradiance_cell, precipitation_cell
from .wording import (
    NOTE_CF_MEAN,
    NOTE_DAILY_MEAN,
    SETTLEMENT_LABEL,
    SETTLEMENT_NOTE,
    SMP_WEEKLY_LABEL,
)


@dataclass(frozen=True)
class WeekCompare:
    """전주 비교 묶음. `available`이 거짓이면 이번·전주 값 없이 사유만 둔다."""

    comparison: Comparison
    facility_basis: str  # all | common
    current: Totals | None  # 비교에 쓴 이번 주(공통 설비)
    previous: Totals | None
    smp_mean: Decimal | None

    @property
    def available(self) -> bool:
        return self.comparison.available

    def entry(self) -> dict:
        c = self.comparison
        common = list(self.current.facility_ids) if self.facility_basis == "common" and self.current else None
        return {
            "key": c.key,
            "label": c.label,
            "start": c.window.start.isoformat(),
            "end": c.window.end.isoformat(),
            "days": c.window.days,
            "available": c.available,
            "reason": c.reason,
            "common_facility_ids": common,
        }


def week_compare(index, smp, states: Sequence[FacilityState], comparison: Comparison) -> WeekCompare:
    if not comparison.available:
        return WeekCompare(comparison, "all", None, None, None)
    prev = comparison.window
    common = [s for s in states if s.first_day <= prev.end]
    if not common:
        reason = "전주에 기록이 있는 대상 설비가 없어 전주와 비교하지 않았습니다"
        return WeekCompare(Comparison(comparison.key, comparison.label, prev, False, reason), "all", None, None, None)
    basis = "all" if len(common) == len(states) else "common"
    window = prev.shift(7)
    return WeekCompare(
        comparison, basis, totals(index, smp, common, window), totals(index, smp, common, prev), smp_mean(smp, prev)
    )


def kpis(cur: Totals, wc: WeekCompare, alert_levels: Mapping[str, int]) -> list[dict]:
    return [
        {
            "key": "generation",
            "label": "주간 발전량",
            "label_note": None,
            "value": GENERATION.show(cur.generation_kwh),
            "compare": compare_entry(wc, cur, GENERATION),
        },
        {
            "key": "daily_mean_generation",
            "label": "일평균 발전량",
            "label_note": NOTE_DAILY_MEAN,
            "value": DAILY_MEAN.show(cur.daily_mean_kwh),
            "compare": compare_entry(wc, cur, DAILY_MEAN),
        },
        {
            "key": "capacity_factor",
            "label": "평균 이용률",
            "label_note": NOTE_CF_MEAN,
            "value": CAPACITY_FACTOR.show(cur.capacity_factor_pct),
            "compare": compare_entry(wc, cur, CAPACITY_FACTOR),
        },
        {
            "key": "settlement",
            "label": SETTLEMENT_LABEL,
            "label_note": SETTLEMENT_NOTE,
            "value": SETTLEMENT_WEEKLY.show(cur.settlement_won),
            "compare": compare_entry(wc, cur, SETTLEMENT_WEEKLY),
        },
        {
            "key": "alerts",
            "label": "확인 요청",
            "label_note": "정보 알림은 따로 셈",
            "value": dp.count(alert_levels["확인 요청"], "건"),
            "secondary": {"label": "정보", "value": dp.count(alert_levels["정보"], "건")},
            "compare": [],
        },
        {
            "key": "missing_rows",
            "label": "행 누락",
            "label_note": "0 기록과 구분",
            "value": dp.count(len(cur.missing), "설비·일"),
            "compare": [],
        },
    ]


def low_days(cur: Totals) -> list[date]:
    """전체 대상 설비 합계 하위 3일(순위이며 이상 판정이 아님). 행이 하나도 없는 날은 순위에 넣지 않는다."""
    return [d for d, _ in sorted(cur.daily_kwh.items(), key=lambda x: (x[1], x[0]))[:3]]


def daily_rows(index: GenIndex, states, cur: Totals, weather, lows: Sequence[date]) -> list[dict]:
    missing = {d for _, d in cur.missing}
    zero = {d for _, d in cur.zero}
    ids = [s.facility_id for s in states]
    out = []
    for day in cur.window.dates():
        before = same_weekday_before(day)
        prev_rows = [index[(f, before)] for f in ids if before and (f, before) in index]
        prev = (
            dp.mwh(sum((r.kwh or Decimal(0) for r in prev_rows), Decimal(0)))
            if prev_rows
            else dp.not_comparable("MWh", SAME_WEEKDAY_OUTSIDE if before is None else "비교 날짜에 기록 없음", 3)
        )
        flags = [
            *(["missing_row"] if day in missing else []),
            *(["zero_record"] if day in zero else []),
            *(["low_rank"] if day in lows else []),
        ]
        out.append(
            {
                "date": day.isoformat(),
                "weekday": dp.weekday(day),
                "generation": dp.mwh(cur.daily_kwh.get(day), "이날 기록된 설비 없음"),
                "prev_same_weekday": prev,
                "facilities_recorded": sum(1 for f in ids if (f, day) in index),
                "facilities_expected": len(eligible_on(states, day)),
                "irradiance": irradiance_cell(weather, day),
                "precipitation": precipitation_cell(weather, day),
                "flags": flags,
            }
        )
    return out


def smp_section(smp, window: Window, wc: WeekCompare) -> dict:
    prev = (
        dp.won_per_kwh(wc.smp_mean)
        if wc.smp_mean is not None
        else dp.not_comparable("원/kWh", wc.comparison.reason or "비교 불가")
    )
    return {
        "label": SMP_WEEKLY_LABEL,
        "current": dp.won_per_kwh(smp_mean(smp, window)),
        "compare": [{"to": wc.comparison.key, "value": prev}],
    }
