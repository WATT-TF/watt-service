"""일별 표의 기상 칸(일사·강수) — 값이 없을 때 이유를 나눠 적는다(README 35·36행, 용어집 5절).

- 미제공: 02에 그날 행이 없음(2026년 등, README 12행 02는 2025-12-31까지).
- 관측 전: 일사 관측 시간이 0이고 2024-03-06 이전(`NO_IRRADIANCE_BEFORE_2024_03` 대상).
- 결측: 행은 있는데 값이 비어 있음(2024-03-06처럼 일부만 관측된 날, 낮 시간 관측이 빠진 부분 관측일).
  2024-03-07 이후 결측일은 caveat 코드 대상이 아니라 `partial_weather_days`·각주로 적는다(README 36행).
기상값을 0으로 채우거나 다른 값으로 대신하지 않는다. 기상 설명 문장도 만들지 않는다(용어집 5절).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal

from ..query.caveats import IRRADIANCE_MISSING_UNTIL
from .display import fmt
from .inputs import WeatherRecord

DISPLAY = {"before_observation": "관측 전", "missing": "결측", "not_provided": "미제공"}


def weather_index(rows: Iterable[WeatherRecord]) -> dict[date, WeatherRecord]:
    index: dict[date, WeatherRecord] = {}
    for row in rows:
        index.setdefault(row.day, row)
    return index


def _cell(value: Decimal | None, unit: str, nd: int, status: str) -> dict:
    if status == "ok" and value is not None:
        return {"value": float(value), "unit": unit, "display": fmt(value, nd), "status": "ok"}
    return {"value": None, "unit": unit, "display": DISPLAY[status], "status": status}


def irradiance_status(row: WeatherRecord | None, day: date) -> str:
    if row is None:
        return "not_provided"
    if row.irradiance is not None:
        return "ok"
    if row.irradiance_hours == 0 and day <= IRRADIANCE_MISSING_UNTIL:
        return "before_observation"
    return "missing"


def irradiance_cell(index: Mapping[date, WeatherRecord], day: date) -> dict:
    row = index.get(day)
    return _cell(row.irradiance if row else None, "MJ/m²", 2, irradiance_status(row, day))


def precipitation_cell(index: Mapping[date, WeatherRecord], day: date) -> dict:
    row = index.get(day)
    status = "not_provided" if row is None else "ok" if row.precipitation is not None else "missing"
    return _cell(row.precipitation if row else None, "mm", 1, status)


def partial_weather_days(index: Mapping[date, WeatherRecord], days: Iterable[date]) -> list[date]:
    """caveat 코드가 없는 일사 결측일(2024-03-07 이후 행은 있는데 일사가 빈 날)."""
    return [d for d in days if d > IRRADIANCE_MISSING_UNTIL and irradiance_status(index.get(d), d) == "missing"]
