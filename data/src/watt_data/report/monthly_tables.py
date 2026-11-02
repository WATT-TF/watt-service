"""월간 본문의 표 — 본부별(hq_table)·13개월 추이(trend_13m)·추정 정산액 변화(settlement_change).

- 본부별: 보령·신보령 발전량·비중(당월 합계 대비)·연 누계, 전월 대비는 그 본부의 공통 설비로(v2 2-3 4절).
- 13개월 추이: 보고서 달까지. 달마다 그달 말까지 첫 기록이 있는 대상 설비의 합. 데이터 기간 밖 달은 값 없이 사유(그래프에서
  0으로 잇지 않는다), 직전 달과 설비 구성이 다르면 표시한다.
- 추정 정산액 변화: 당월·전월·전년 동월의 추정 정산액·발전량·추정 정산단가·SMP 주간평균의 월평균과, 전월 대비
  "추정 정산액 비 = 발전량 비 × 추정 정산단가 비"(산술 관계, 원인별 기여율 아님, v2 2-7·v2.1 9-3).
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from . import display as dp
from .aggregate import Totals, smp_mean, totals
from .facilities import FacilityState, GenIndex
from .monthly import Basis, unit_price
from .period import DATA_START, Window, trend_months
from .wording import RELATION_TAIL, UNIT_PRICE_LABEL, UNIT_PRICE_NOTE

TREND_OUTSIDE = f"제공 데이터 기간({DATA_START.isoformat()}~) 밖"


def _sum(t: Totals, ids: Sequence[str]) -> Decimal:
    wanted = set(ids)
    return sum((r.kwh or Decimal(0) for r in t.rows if r.facility_id in wanted), Decimal(0))


def hq_rows(states: Sequence[FacilityState], cur: Totals, prev: Basis, ytd: Totals | None, ytd_reason: str) -> list:
    rows = []
    for hq in ("보령", "신보령"):
        ids = [s.facility_id for s in states if s.hq == hq]
        if not ids:
            continue
        gen = _sum(cur, ids)
        common = [f for f in ids if f in prev.facility_ids]
        if prev.available and common:
            before = _sum(prev.previous, common)
            prev_gen, change = dp.mwh(before), dp.change_pct(_sum(prev.current, common), before)
        else:
            reason = prev.reason if not prev.available else "전월에 기록이 있는 설비 없음"
            prev_gen, change = dp.not_comparable("MWh", reason, 3), dp.not_comparable("%", reason)
        rows.append(
            {
                "hq": hq,
                "facility_ids": ids,
                "compare_facility_ids": None if not prev.available or common == ids else common,
                "generation": dp.mwh(gen),
                "prev_generation": prev_gen,
                "change": change,
                "ytd_generation": dp.mwh(_sum(ytd, ids)) if ytd else dp.mwh(None, ytd_reason),
                "share": dp.pct(gen / cur.generation_kwh * 100 if cur.generation_kwh else None, "당월 합계 0"),
            }
        )
    return rows


def trend_rows(index: GenIndex, smp, states: Sequence[FacilityState], window: Window) -> tuple[list, list[Totals]]:
    """(추이 행, 계산에 쓴 달 집계). 오래된 달부터."""
    rows, used, before = [], [], None
    for month in trend_months(window):
        label = month.start.strftime("%Y-%m")
        if month.start < DATA_START:
            rows.append(
                {
                    "month": label,
                    "available": False,
                    "reason": TREND_OUTSIDE,
                    "generation": dp.mwh(None, TREND_OUTSIDE),
                    "settlement": dp.num(None, "원", 1, "만 원", reason=TREND_OUTSIDE),
                    "facility_count": 0,
                    "composition_changed": False,
                }
            )
            continue
        members = [s for s in states if s.first_day <= month.end]
        t = totals(index, smp, members, month)
        used.append(t)
        ids = {s.facility_id for s in members}
        rows.append(
            {
                "month": label,
                "available": True,
                "reason": None,
                "generation": dp.mwh(t.generation_kwh),
                "settlement": dp.won_monthly(t.settlement_won),
                "facility_count": len(ids),
                "composition_changed": before is not None and ids != before,
            }
        )
        before = ids
    return rows, used


def _row(key: str, label: str, t: Totals, smp) -> dict:
    price = unit_price(t)
    return {
        "key": key,
        "label": label,
        "settlement": dp.won_monthly(t.settlement_won),
        "generation": dp.mwh(t.generation_kwh),
        "unit_price": dp.won_per_kwh(price, "발전량 합계 0"),
        "smp_daytime_mean": dp.won_per_kwh(smp_mean(smp, t.window)),
    }


def _dot_month(window: Window) -> str:
    return window.start.strftime("%Y.%m")


def settlement_change(
    index: GenIndex, smp, states: Sequence[FacilityState], window: Window, prev: Basis, yoy: Basis
) -> dict:
    all_ids = tuple(s.facility_id for s in states)
    cur = prev.current if prev.available else totals(index, smp, states, window)
    note = f", 공통 {len(cur.facility_ids)}기" if prev.facility_basis == "common" else ""
    rows = [_row("current", f"당월({_dot_month(window)}{note})", cur, smp)]
    if prev.available:
        rows.append(_row("prev_month", f"전월({_dot_month(prev.comparison.window)})", prev.previous, smp))
    else:
        na = prev.reason
        rows.append(
            {
                "key": "prev_month",
                "label": f"전월({_dot_month(prev.comparison.window)})",
                "settlement": dp.not_comparable("원", na, 1),
                "generation": dp.not_comparable("MWh", na, 3),
                "unit_price": dp.not_comparable("원/kWh", na),
                "smp_daytime_mean": dp.not_comparable("원/kWh", na),
            }
        )
    if yoy.available:
        extra = f", {len(yoy.facility_ids)}기" if yoy.facility_ids != cur.facility_ids else ""
        rows.append(
            _row("prev_year_month", f"전년 동월({_dot_month(yoy.comparison.window)}{extra})", yoy.previous, smp)
        )
    ratios, relation = _ratios(cur, prev)
    return {
        "facility_basis": prev.facility_basis,
        "facility_ids": list(cur.facility_ids if prev.available else all_ids),
        "rows": rows,
        "ratios": ratios,
        "relation_text": relation,
        "footnote": UNIT_PRICE_NOTE,
    }


def _ratios(cur: Totals, prev: Basis) -> tuple[dict, str]:
    now_price = unit_price(cur)
    before = prev.previous
    before_price = unit_price(before) if before else None
    if (
        not prev.available
        or not before.settlement_won
        or not before.generation_kwh
        or not now_price
        or not before_price
    ):
        reason = prev.reason if not prev.available else "전월 값이 0이라 비율을 내지 않았습니다"
        na = dp.not_comparable("배", reason, 4)
        return {"to": "prev_month", "settlement": na, "generation": na, "unit_price": na}, f"{reason.rstrip('.')}."
    s = cur.settlement_won / before.settlement_won
    g = cur.generation_kwh / before.generation_kwh
    u = now_price / before_price
    text = (
        f"추정 정산액 비 {dp.fmt(s, 4)} ≈ 발전량 비 {dp.fmt(g, 4)} × {UNIT_PRICE_LABEL} 비 {dp.fmt(u, 4)} (당월 ÷ 전월). "
        f"{RELATION_TAIL}"
    )
    ratios = {
        "to": "prev_month",
        "settlement": dp.num(s, "배", 4),
        "generation": dp.num(g, "배", 4),
        "unit_price": dp.num(u, "배", 4),
    }
    return ratios, text
