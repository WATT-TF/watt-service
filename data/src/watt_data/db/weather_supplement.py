"""2026년 기상 보완 — 홈 전일 날씨 카드 전용(DEC-20261103-01).

제공 02는 2025-12-31까지라(README 12행) 2026년 날짜의 홈 기상 카드는 자료 없음이었다. 회사 허락에 따라
팀이 기상청 API허브(ASOS 235 보령 시간자료)로 받은 2026-01-01~2026-08-31 값을 02 데이터 사전의 일 집계
규칙(README 4·5행)으로 묶어 `weather_2026_api.csv`에 두고, 카드에만 보인다.

- 같은 규칙을 2023~2025 수집본에 적용하면 02와 16,440칸 중 16,416칸(99.85%)이 같다(팀 대조, 저장소 밖
  `ASOS_02_compare`). 다른 칸은 API 응답에 시간 행이 빠진 날이다.
- 강수량 = 당일 00~23시 RN 합(02와 같은 규칙). 기상청 일강수량(RN_DAY 마감값)과는 날짜 귀속이 달라 다를 수 있다.
- 제공 데이터가 아니다. 채점 경로(`get_weather`·`NO_WEATHER_2026` 판정)·운영보고서·알림(효율 저하일)은 이 값을 쓰지 않는다.
- 빈 칸은 그대로 비운다(0이나 다른 값으로 채우지 않는다). `관측시간수` < 24인 날은 있는 시간만으로 묶은 값이다.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path

FILE = Path(__file__).with_name("weather_2026_api.csv")
SUPPLEMENT_ID = "kma-asos235-2026-v1"
LABEL = "기상청 API 보완(제공 데이터 아님)"
SOURCE = "기상청 API허브 ASOS 보령(235) 시간자료"
RULE = "제공 02와 같은 일 집계 규칙"


@dataclass(frozen=True)
class SupplementDay:
    day: date
    values: dict[str, Decimal | None]  # 02 열 이름 → 값
    irradiance_hours: int | None
    observed_hours: int | None
    missing_hours: tuple[str, ...]  # API 응답에 없던 시각(HH)


def _dec(text: str) -> Decimal | None:
    return Decimal(text) if text.strip() else None


def _int(text: str) -> int | None:
    return int(text) if text.strip() else None


@cache
def _days() -> dict[date, SupplementDay]:
    with FILE.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    days = {}
    for row in rows:
        day = date.fromisoformat(row.pop("일자"))
        irradiance_hours, observed = _int(row.pop("일사관측시간수")), _int(row.pop("관측시간수"))
        missing = tuple(h for h in row.pop("API누락시각").split(",") if h)
        days[day] = SupplementDay(day, {k: _dec(v) for k, v in row.items()}, irradiance_hours, observed, missing)
    return days


def supplement_for(day: date) -> SupplementDay | None:
    """그날 보완 행. 없으면 None(보완 범위 밖이거나 API에 그날 행이 없음)."""
    return _days().get(day)


def supplement_info(sup: SupplementDay) -> dict:
    """카드 `supplement` 칸(be WeatherSupplement 모양)."""
    return {
        "id": SUPPLEMENT_ID,
        "label": LABEL,
        "source": SOURCE,
        "rule": RULE,
        "observed_hours": sup.observed_hours,
        "missing_hours": list(sup.missing_hours),
    }
