"""PDF 첫머리 요약 3문장 — 템플릿에 계산된 값만 넣는다(LLM을 쓰지 않는다, v2 2-1).

용어집 3절의 사용자 가정("숫자 + 어디서 나왔는지 + 믿어도 되는지 — 3문장 안")에 맞춘다.
① 발전 실적 ② 추정 정산액 변화 ③ 확인사항·자료 한계. 원인을 말하지 않는다(README 52행, 11 3절).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from .display import dot, fmt
from .period import Window
from .weekly import WeekCompare
from .wording import NO_CAUSE, SETTLEMENT_FULL, UNIT_PRICE_LABEL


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


# ---------- 월간 ----------
def _won_words(won: Decimal) -> str:
    """요약문 금액: 약 1억 2,315만 원(억 표현은 요약문에서만, v2.1 2-3)."""
    man = int((won / 10000).quantize(Decimal(1), ROUND_HALF_UP))
    eok, rest = divmod(man, 10000)
    if not eok:
        return f"약 {rest:,}만 원"
    return f"약 {eok}억 원" if not rest else f"약 {eok}억 {rest:,}만 원"


def _change(now: Decimal | None, before: Decimal | None) -> Decimal | None:
    return None if now is None or not before else (now / before - 1) * 100


def _word(change: Decimal) -> str:
    return f"{fmt(abs(change), 2)}% {'증가' if change >= 0 else '감소'}"


def _basis_note(basis) -> str:
    return f"(공통 설비 {len(basis.facility_ids)}기 기준)" if basis.facility_basis == "common" else ""


def monthly_sentences(window: Window, cur, bases: dict, alerts: list[dict], late: dict) -> list[str]:
    """① 발전 실적(전월·전년 동월) ② 추정 정산액(전월)·추정 정산단가 ③ 확인사항·자료 한계. 원인 표현 없음."""
    prev, yoy = bases["prev_month"], bases["prev_year_month"]
    any_common = any(b.available and b.facility_basis == "common" for b in (prev, yoy))
    head = f"{window.start.year}년 {window.start.month}월 발전량은 {fmt(cur.generation_kwh / 1000, 3)} MWh"
    head += f"({len(cur.facility_ids)}기)" if any_common else ""
    clauses = []
    if prev.available and (c := _change(prev.current.generation_kwh, prev.previous.generation_kwh)) is not None:
        daily = _change(prev.current.daily_mean_kwh, prev.previous.daily_mean_kwh)
        if daily is None:
            clauses.append(f"전월{_basis_note(prev)}보다 {_word(c)}")
        elif (daily >= 0) == (c >= 0):  # 방향이 같으면 시안 문형 "4.10%(일평균 기준 7.57%) 증가"
            clauses.append(
                f"전월{_basis_note(prev)}보다 {fmt(abs(c), 2)}%(일평균 기준 {fmt(abs(daily), 2)}%) {'증가' if c >= 0 else '감소'}"
            )
        else:  # 합계와 일평균 방향이 다르면 따로 적는다
            clauses.append(f"전월{_basis_note(prev)}보다 {_word(c)}(일평균 기준 {_word(daily)})")
    if yoy.available and (c := _change(yoy.current.generation_kwh, yoy.previous.generation_kwh)) is not None:
        clauses.append(f"전년 동월{_basis_note(yoy)}보다 {_word(c)}")
    if clauses:
        s1 = f"{head}{'이며,' if any_common else '로'} {', '.join(clauses)}했습니다."
    else:
        s1 = f"{head}이며, {prev.reason.rstrip('.')}."
    money = f"{SETTLEMENT_FULL}은 {_won_words(cur.settlement_won)}"
    price = cur.settlement_won / cur.generation_kwh if cur.generation_kwh else None
    tail = (
        f"{UNIT_PRICE_LABEL}는 {fmt(price, 2)}원/kWh입니다."
        if price is not None
        else f"발전량 합계가 0이라 {UNIT_PRICE_LABEL}는 없습니다."
    )
    c = _change(prev.current.settlement_won, prev.previous.settlement_won) if prev.available else None
    if c is None:
        s2 = f"{money}이며, 전월과 비교하지 않았고, {tail}"
    elif prev.facility_basis == "common":
        s2 = f"{money}이며, 공통 설비 {len(prev.facility_ids)}기 기준으로 전월보다 {_word(c)}했고, {tail}"
    else:
        s2 = f"{money}으로 전월보다 {_word(c)}했고, {tail}"
    excluded = [
        b.comparison.label for b in (prev, yoy, bases["prev_year_ytd"]) if b.available and b.facility_basis == "common"
    ]
    return [s1, s2, _monthly_alert_sentence(alerts, late, excluded)]


def _monthly_alert_sentence(alerts: list[dict], late: dict, excluded: list[str]) -> str:
    """`excluded`: 공통 설비로 비교해 늦게 시작한 설비를 뺀 비교 이름(전월·전년 동월 등)."""
    asks = sum(a["level"] == "확인 요청" for a in alerts)
    infos = sum(a["level"] == "정보" for a in alerts)
    if asks:
        return f"확인 요청 {asks}건·정보 {infos}건이 있으며, {NO_CAUSE}"
    if excluded and late:
        ids = "·".join(sorted(late))
        firsts = sorted({d.isoformat() for d in late.values()})
        head = f"확인 요청 알림은 없고 정보 {infos}건이 있으며, " if infos else "확인 요청 알림은 없으며, "
        return f"{head}{ids}은 {'·'.join(firsts)}부터 기록이 있어 {'·'.join(excluded)} 비교에서 뺐습니다."
    return f"확인 요청 알림은 없고 정보 {infos}건이 있습니다." if infos else "확인 요청·정보 알림은 없습니다."
