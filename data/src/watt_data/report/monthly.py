"""월간 본문의 비교 묶음과 요약 지표(kpis)·SMP 절 — v2 2-3(핵심 지표 6칸)·2-4(비교 규칙).

- 비교 4종(전월·전년 동월·연 누계·전년 동일 누계)마다 비교에 쓸 설비를 따로 정한다: 비교 기간 종료일까지 첫 기록이
  있는 대상 설비(공통 설비). 대상 설비와 다르면 `facility_basis="common"`이고 그 설비로만 이번·비교 기간을 다시 더한다.
  새 설비를 과거에 0으로 채워 증감률을 만들지 않는다.
- 비교 기간이 데이터 기간 밖에 걸치면 비교하지 않고 사유를 둔다. 연 누계는 연초부터 자료가 있어야 낸다.
- 금액은 만 원(소수 1자리) 표시, 값은 원 단위 반올림 전(v2.1 2-3). SMP 평균은 날짜별 단순평균(README 63행).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from . import display as dp
from .aggregate import Totals, smp_mean, totals
from .facilities import FacilityState, GenIndex
from .kpi import CAPACITY_FACTOR, DAILY_MEAN, GENERATION, SETTLEMENT_MONTHLY, compare_entry
from .period import Comparison, Window
from .wording import (
    NOTE_CF_MEAN,
    NOTE_SMP_MEAN,
    SETTLEMENT_LABEL,
    SETTLEMENT_NOTE,
    SMP_MONTHLY_KPI,
    SMP_MONTHLY_LABEL,
)

NO_COMMON = "비교 기간에 기록이 있는 대상 설비가 없어 비교하지 않았습니다"


@dataclass(frozen=True)
class Basis:
    """비교 하나: 비교 기간과, 비교에 쓴 설비로 낸 이번(`current`)·비교(`previous`) 집계."""

    comparison: Comparison
    facility_basis: str  # all | common
    current: Totals | None
    previous: Totals | None

    @property
    def available(self) -> bool:
        return self.comparison.available

    @property
    def reason(self) -> str:
        return self.comparison.reason or "비교 불가"

    @property
    def facility_ids(self) -> tuple[str, ...]:
        return self.current.facility_ids if self.current else ()

    def entry(self, show_common: bool = True) -> dict:
        c = self.comparison
        return {
            "key": c.key,
            "label": c.label,
            "start": c.window.start.isoformat(),
            "end": c.window.end.isoformat(),
            "days": c.window.days,
            "available": c.available,
            "reason": c.reason,
            "common_facility_ids": list(self.facility_ids) if show_common and self.facility_basis == "common" else None,
        }


def make_basis(index: GenIndex, smp, states: Sequence[FacilityState], comparison: Comparison, current: Window) -> Basis:
    """`current`(이번 기간)과 `comparison.window`(비교 기간)를 공통 설비로 더한다."""
    if not comparison.available:
        return Basis(comparison, "all", None, None)
    common = [s for s in states if s.first_day <= comparison.window.end]
    if not common:
        return Basis(
            Comparison(comparison.key, comparison.label, comparison.window, False, NO_COMMON), "all", None, None
        )
    basis = "all" if len(common) == len(states) else "common"
    return Basis(comparison, basis, totals(index, smp, common, current), totals(index, smp, common, comparison.window))


def _smp_compare(smp, window: Window, prev: Basis) -> dict:
    if not prev.available:
        value, change = dp.not_comparable("원/kWh", prev.reason), dp.not_comparable("%", prev.reason)
    else:
        before = smp_mean(smp, prev.comparison.window)
        value, change = dp.won_per_kwh(before), dp.change_pct(smp_mean(smp, window), before)
    now = dp.won_per_kwh(smp_mean(smp, window))
    return {
        "to": "prev_month",
        "basis": "total",
        "facility_basis": "all",
        "current": now,
        "value": value,
        "change": change,
    }


def kpis(
    cur: Totals,
    ytd: Totals | None,
    bases: Mapping[str, Basis],
    smp,
    alert_levels: Mapping[str, int],
) -> list[dict]:
    prev, yoy, prev_ytd = bases["prev_month"], bases["prev_year_month"], bases["prev_year_ytd"]
    ytd_reason = bases["ytd"].reason
    return [
        {
            "key": "generation",
            "label": "월간 발전량",
            "label_note": None,
            "value": GENERATION.show(cur.generation_kwh),
            "compare": [
                *compare_entry(prev, cur, GENERATION),
                *compare_entry(prev, cur, DAILY_MEAN),
                *compare_entry(yoy, cur, GENERATION),
            ],
        },
        {
            "key": "ytd_generation",
            "label": "연 누계 발전량",
            "label_note": None,
            "value": dp.mwh(ytd.generation_kwh) if ytd else dp.mwh(None, ytd_reason),
            "compare": (
                [*compare_entry(prev_ytd, ytd, GENERATION), *compare_entry(prev_ytd, ytd, DAILY_MEAN)] if ytd else []
            ),
        },
        {
            "key": "capacity_factor",
            "label": "평균 이용률",
            "label_note": NOTE_CF_MEAN,
            "value": CAPACITY_FACTOR.show(cur.capacity_factor_pct),
            "compare": compare_entry(prev, cur, CAPACITY_FACTOR),
        },
        {
            "key": "settlement",
            "label": SETTLEMENT_LABEL,
            "label_note": SETTLEMENT_NOTE,
            "value": SETTLEMENT_MONTHLY.show(cur.settlement_won),
            "compare": compare_entry(prev, cur, SETTLEMENT_MONTHLY),
        },
        {
            "key": "smp_daytime_mean",
            "label": SMP_MONTHLY_KPI,
            "label_note": NOTE_SMP_MEAN,
            "value": dp.won_per_kwh(smp_mean(smp, cur.window)),
            "compare": [_smp_compare(smp, cur.window, prev)],
        },
        {
            "key": "alerts",
            "label": "확인 요청",
            "label_note": "정보 알림은 따로 셈",
            "value": dp.count(alert_levels["확인 요청"], "건"),
            "secondary": {"label": "정보", "value": dp.count(alert_levels["정보"], "건")},
            "compare": [],
        },
    ]


def smp_section(smp, window: Window, prev: Basis) -> dict:
    compare = _smp_compare(smp, window, prev)
    return {
        "label": SMP_MONTHLY_LABEL,
        "current": compare["current"],
        "compare": [{"to": "prev_month", "value": compare["value"]}],
    }


def unit_price(t: Totals) -> Decimal | None:
    """추정 정산단가 = Σ(발전량 × SMP) ÷ Σ발전량(같은 행). 발전량 합이 0이면 없음(v2.1 2-3)."""
    return t.settlement_won / t.generation_kwh if t.generation_kwh else None
