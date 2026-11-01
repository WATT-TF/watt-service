"""요약 지표(kpis)의 비교 칸 — 주간·월간 공용.

비교 묶음(`Comparable`)은 비교 기간 하나와, 비교에 쓴 설비(구성이 다르면 공통 설비)로 낸 이번·비교 기간 집계를 가진다.
증감률은 반올림 전 값으로 계산하고(이용률은 %p 차이), 비교할 수 없으면 사유를 둔다(0으로 채우지 않는다).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from . import display as dp
from .aggregate import Totals
from .period import Comparison


class Comparable(Protocol):
    comparison: Comparison
    facility_basis: str
    current: Totals | None
    previous: Totals | None

    @property
    def available(self) -> bool: ...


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
SETTLEMENT_WEEKLY = Metric(lambda t: t.settlement_won, dp.won_weekly, "원", 0)
SETTLEMENT_MONTHLY = Metric(lambda t: t.settlement_won, dp.won_monthly, "원", 1)


def compare_entry(wc: Comparable, cur: Totals, m: Metric) -> list[dict]:
    """요약 지표 비교 칸 하나. 비교할 수 없으면 이번 값만 두고 비교 값·증감은 사유로 둔다."""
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
