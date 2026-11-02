"""PDF 첫머리 요약 3문장 — 템플릿에 계산된 값만 넣는다(LLM을 쓰지 않는다, v2 2-1).

용어집 3절의 사용자 가정("숫자 + 어디서 나왔는지 + 믿어도 되는지 — 3문장 안")에 맞춘다.
① 발전 실적 ② 추정 정산액 변화 ③ 확인사항·자료 한계. 원인을 말하지 않는다(README 52행, 11 3절).
"""

from __future__ import annotations

from decimal import Decimal

from .display import dot, fmt
from .period import Window
from .weekly import WeekCompare
from .wording import NO_CAUSE, SETTLEMENT_FULL


def _direction(current: Decimal, previous: Decimal) -> str:
    change = (current / previous - 1) * 100
    if change == 0:
        return "전주와 같았습니다."
    return f"전주보다 {fmt(abs(change), 2)}% {'증가' if change > 0 else '감소'}했습니다."


def _compared(head: str, value_text: str, ro: str, now: Decimal | None, before: Decimal | None, wc: WeekCompare) -> str:
    """`ro`는 값 뒤 조사(MWh로·원으로)."""
    if not wc.available:
        return f"{head} {value_text}이며, {(wc.comparison.reason or '전주와 비교하지 않았습니다').rstrip('.')}."
    if now is None or before is None or before == 0:
        return f"{head} {value_text}이며, 전주 값이 없거나 0이라 증감률을 내지 않았습니다."
    if wc.facility_basis == "common":
        n = len(wc.current.facility_ids) if wc.current else 0
        return f"{head} {value_text}이며, 전주에도 기록이 있는 설비 {n}기 기준으로는 {_direction(now, before)}"
    return f"{head} {value_text}{ro} {_direction(now, before)}"


def weekly_sentences(
    window: Window,
    generation_kwh: Decimal,
    settlement_won: Decimal,
    wc: WeekCompare,
    alerts: list[dict],
    irradiance_note: str | None,
) -> list[str]:
    head = f"이번 주({dot(window.start)}~{dot(window.end)[5:]}) 발전량은"
    s1 = _compared(
        head,
        f"{fmt(generation_kwh / 1000, 3)} MWh",
        "로",
        wc.current.generation_kwh if wc.current else None,
        wc.previous.generation_kwh if wc.previous else None,
        wc,
    )
    s2 = _compared(
        f"{SETTLEMENT_FULL}은",
        f"{fmt(settlement_won, 0)}원",
        "으로",
        wc.current.settlement_won if wc.current else None,
        wc.previous.settlement_won if wc.previous else None,
        wc,
    )
    if not wc.available:
        s2 = f"{SETTLEMENT_FULL}은 {fmt(settlement_won, 0)}원이며, 같은 이유로 전주와 비교하지 않았습니다."
    s3 = _alert_sentence(window, alerts, irradiance_note)
    return [s1, s2, s3]


def _alert_sentence(window: Window, alerts: list[dict], irradiance_note: str | None) -> str:
    asks = [a for a in alerts if a["level"] == "확인 요청"]
    if asks:
        first = min(asks, key=lambda a: (max(a["start"], window.start.isoformat()), a["facility_id"]))
        day = max(first["start"], window.start.isoformat())
        which = "" if len(asks) == 1 else "가장 이른 건 "
        return (
            f"확인 요청 알림 {len(asks)}건({which}{first['facility_id']} {dot(day)} {first['type_label']})이 있으며, "
            f"{NO_CAUSE}"
        )
    if irradiance_note:
        return f"확인 요청 알림은 없으며, {irradiance_note}"
    return "확인 요청 알림은 없습니다."
