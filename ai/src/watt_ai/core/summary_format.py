"""요약 표시 형식(DEC-20261027-03 "템플릿 요약 문구 형식"): 값·단위·날짜·기간 → 문자열. 순수 함수만 둔다."""

from __future__ import annotations

from calendar import monthrange
from datetime import date

# 단위별 표시 자릿수는 이 표 한 곳에서 정한다. 표에 없는 단위는 소수 1자리
_DECIMALS = {"원": 0, "일": 0, "건": 0, "kWh/kW/MJ": 3}
_DEFAULT_DECIMALS = 1
_ATTACHED_UNITS = frozenset({"%", "%p", "원", "일", "건", "배", "할", "°C"})


def quantity(value: float, unit: str) -> str:
    """표시 자릿수로 반올림하고 천 단위 쉼표와 단위를 붙인다(`69,589.2 kWh`, `30일`). `+ 0.0`은 `-0.0` 표기를 막는다."""
    decimals = _DECIMALS.get(unit, _DEFAULT_DECIMALS)
    number = f"{round(value, decimals) + 0.0:,.{decimals}f}"
    return f"{number}{unit}" if unit in _ATTACHED_UNITS else f"{number} {unit}"


def korean_date(day: date) -> str:
    return f"{day.year}년 {day.month}월 {day.day}일"


def korean_period(start: date, end: date) -> str:
    """하루는 날짜, 한 달 전체는 연월, 그 밖은 `시작~끝`."""
    if start == end:
        return korean_date(start)
    if (start.year, start.month) == (end.year, end.month):
        if start.day == 1 and end.day == monthrange(end.year, end.month)[1]:
            return f"{start.year}년 {start.month}월"
    return f"{korean_date(start)}~{korean_date(end)}"
