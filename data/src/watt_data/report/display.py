"""본문 숫자 칸(`num`) 만들기 — 값(반올림 전)과 표시 문자열을 함께 둔다.

계약 v1.0: 템플릿·화면은 계산하지 않고 `display`만 보인다. 반올림은 여기서 표시할 때만 한다
(제공 README_데이터사전 68행 취지: 값은 반올림 전, 표시용 반올림은 따로).
`docs/guides/운영보고서_BE전달/contract/make_fake_examples.py`의 표시 함수를 옮긴 것이다(가짜 예시와 같은 표기).
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

Number = Decimal | float | int
NOT_COMPARABLE = "비교 불가"
EMPTY = "—"
WEEKDAYS = "월화수목금토일"


def _decimal(x: Number) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(repr(x)) if isinstance(x, float) else Decimal(x)


def fmt(x: Number, nd: int, sign: bool = False) -> str:
    """천 단위 쉼표, 소수 `nd`자리 반올림(사사오입). 음수는 유니코드 빼기 기호(−)."""
    d = _decimal(x).quantize(Decimal(1).scaleb(-nd), ROUND_HALF_UP)
    text = f"{abs(d):,.{nd}f}"
    if sign:
        return ("+" if d > 0 else "−" if d < 0 else "") + text
    return ("−" if d < 0 else "") + text


def _json_value(x: Number) -> float | int:
    if isinstance(x, int):
        return x
    return float(x)


def num(
    value: Number | None,
    unit: str,
    nd: int,
    display_unit: str | None = None,
    *,
    scale: Number = 1,
    sign: bool = False,
    reason: str | None = None,
    empty: str = EMPTY,
) -> dict[str, Any]:
    """계약 `num`. 값이 없으면 `display`에 사유 표기(—·비교 불가 등)를 넣고 `reason`을 꼭 채운다."""
    if value is None:
        return {
            "value": None,
            "unit": unit,
            "display": empty,
            "display_unit": display_unit,
            "reason": reason or "값 없음",
        }
    shown = _decimal(value) / _decimal(scale) if scale != 1 else _decimal(value)
    return {
        "value": _json_value(value),
        "unit": unit,
        "display": fmt(shown, nd, sign),
        "display_unit": display_unit or unit,
    }


def not_comparable(unit: str, reason: str, nd: int = 2) -> dict[str, Any]:
    return num(None, unit, nd, reason=reason, empty=NOT_COMPARABLE)


def mwh(kwh: Number | None, reason: str | None = None) -> dict[str, Any]:
    """kWh 값을 MWh 칸으로(소수 3자리)."""
    return num(None if kwh is None else _decimal(kwh) / 1000, "MWh", 3, reason=reason)


def won_weekly(value: Number | None) -> dict[str, Any]:
    return num(value, "원", 0, "원")


def won_monthly(value: Number | None) -> dict[str, Any]:
    """월간 금액은 만 원, 소수 1자리(v2.1 9-5 결정)."""
    return num(value, "원", 1, "만 원", scale=10000)


def pct(value: Number | None, reason: str | None = None) -> dict[str, Any]:
    return num(value, "%", 2, reason=reason)


def change_pct(current: Number | None, previous: Number | None, reason: str | None = None) -> dict[str, Any]:
    """증감률(%) = (이번 ÷ 비교 − 1) × 100. 반올림 전 값으로 계산하고, 비교값이 0·없음이면 사유로 둔다."""
    if current is None or previous is None or _decimal(previous) == 0:
        return not_comparable("%", reason or ("비교 기간 값이 0" if previous is not None else "비교 기간 값 없음"))
    return num((_decimal(current) / _decimal(previous) - 1) * 100, "%", 2, sign=True)


def change_pp(current: Number | None, previous: Number | None, reason: str | None = None) -> dict[str, Any]:
    """%p 차이(이용률 등)."""
    if current is None or previous is None:
        return not_comparable("%p", reason or "비교 기간 값 없음")
    return num(_decimal(current) - _decimal(previous), "%p", 2, sign=True)


def won_per_kwh(value: Number | None, reason: str | None = None) -> dict[str, Any]:
    return num(value, "원/kWh", 2, reason=reason)


def kw(value: Number | None) -> dict[str, Any]:
    """설비용량. 01 값의 자릿수(예: 937.95)를 줄이지 않도록 최대 2자리로 보이고 끝의 0은 뺀다."""
    if value is None:
        return num(None, "kW", 0)
    d = _decimal(value)
    nd = max(0, min(2, -d.normalize().as_tuple().exponent))
    return num(value, "kW", nd)


def count(value: int, unit: str) -> dict[str, Any]:
    return num(value, unit, 0)


def dot(day: date | str) -> str:
    """2025-04-14 → 2025.04.14"""
    return (day.isoformat() if isinstance(day, date) else day).replace("-", ".")


def weekday(day: date) -> str:
    return WEEKDAYS[day.weekday()]
