"""주간 본문의 숫자 칸 — 요약 지표(kpis)·일별(daily)·설비별(facility_table)·SMP·확인사항(checks).

비교는 전주 하나다(v2 2-4). 설비 구성이 다르면(전주에 첫 기록이 없던 설비가 있으면) 전주에도 기록이 있는
공통 설비로만 비교하고, 새 설비를 과거에 0으로 채워 증감률을 만들지 않는다. 비교할 수 없으면 사유를 둔다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from . import display as dp
from .aggregate import Totals, smp_mean, totals
from .facilities import FacilityState, GenIndex, eligible_on, facility_period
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


@dataclass(frozen=True)
class Metric:
    """요약 지표 하나의 비교 규칙: 값 고르기, 표시, 비교 불가 칸 단위, 증감 방식(% 또는 %p)."""

    pick: Callable[[Totals], Decimal | None]
    show: Callable[[Decimal | None], dict]
    unit: str
    nd: int
    basis: str = "total"
    points: bool = False  # True면 %p 차이(이용률)


GENERATION = Metric(lambda t: t.generation_kwh, lambda v: dp.mwh(v), "MWh", 3)
DAILY_MEAN = Metric(lambda t: t.daily_mean_kwh, lambda v: dp.mwh(v, "기록 없음"), "MWh", 3, "daily_mean")
CAPACITY_FACTOR = Metric(lambda t: t.capacity_factor_pct, lambda v: dp.pct(v, "기록 없음"), "%", 2, points=True)
SETTLEMENT = Metric(lambda t: t.settlement_won, dp.won_weekly, "원", 0)


def _cmp(wc: WeekCompare, cur: Totals, m: Metric) -> list[dict]:
    key = wc.comparison.key
    if not wc.available:
        reason = wc.comparison.reason or "비교 불가"
        return [
            {
                "to": key,
                "basis": m.basis,
                "facility_basis": "all",
                "current": m.show(m.pick(cur)),
                "value": dp.not_comparable(m.unit, reason, m.nd),
                "change": dp.not_comparable("%p" if m.points else "%", reason),
            }
        ]
    now, before = m.pick(wc.current), m.pick(wc.previous)
    change = dp.change_pp(now, before) if m.points else dp.change_pct(now, before)
    return [
        {
            "to": key,
            "basis": m.basis,
            "facility_basis": wc.facility_basis,
            "current": m.show(now),
            "value": m.show(before),
            "change": change,
        }
    ]


def kpis(cur: Totals, wc: WeekCompare, alert_levels: Mapping[str, int]) -> list[dict]:
    return [
        {
            "key": "generation",
            "label": "주간 발전량",
            "label_note": None,
            "value": GENERATION.show(cur.generation_kwh),
            "compare": _cmp(wc, cur, GENERATION),
        },
        {
            "key": "daily_mean_generation",
            "label": "일평균 발전량",
            "label_note": NOTE_DAILY_MEAN,
            "value": DAILY_MEAN.show(cur.daily_mean_kwh),
            "compare": _cmp(wc, cur, DAILY_MEAN),
        },
        {
            "key": "capacity_factor",
            "label": "평균 이용률",
            "label_note": NOTE_CF_MEAN,
            "value": CAPACITY_FACTOR.show(cur.capacity_factor_pct),
            "compare": _cmp(wc, cur, CAPACITY_FACTOR),
        },
        {
            "key": "settlement",
            "label": SETTLEMENT_LABEL,
            "label_note": SETTLEMENT_NOTE,
            "value": SETTLEMENT.show(cur.settlement_won),
            "compare": _cmp(wc, cur, SETTLEMENT),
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


def facility_rows(index: GenIndex, states, window: Window, wc: WeekCompare) -> list[dict]:
    rows = []
    for s in states:
        fp = facility_period(index, s, window)
        if not wc.available:
            change = None
        elif s.first_day > wc.comparison.window.end:
            change = dp.not_comparable("%", "전주에는 첫 기록 전")
        else:
            prev = facility_period(index, s, wc.comparison.window).generation_kwh
            change = dp.change_pct(fp.generation_kwh, prev)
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
