"""한계·출처 — caveat은 README 적용 조건에 해당하는 것만 넣는다(README 42행: 일괄로 넣으면 한계 명시 실패).

판정 재료는 **보고서에 실제로 쓴 값**이다. 절을 끄면(예: 일별실적) 그 절에서만 쓰는 기상은 쓰지 않은 것으로 본다.
날짜 경계는 `query.caveats`(채점 경로와 같은 상수·함수)를 쓴다.

| 코드 | 보고서에서의 조건 |
|---|---|
| UNIT_CORRECTED_2025H1 | 계산에 쓴 01 행(이번·비교 기간) 중 `단위보정`=Y가 있음(주최 측 회신 10/29: 기간이 아니라 쓴 행) |
| NO_IRRADIANCE_BEFORE_2024_03 | 일사를 표시했고 기간이 2024-03-06 이전을 포함 |
| NO_WEATHER_2026 | 기상을 표시했고 기간이 2026년과 겹침 |
| SHORT_HISTORY_FACILITY | 대상 설비 중 첫 기록일이 01 전체 첫 기록일(제공 데이터 시작)보다 늦은 설비가 있음(설비 ID로 판정하지 않음) |
| ESTIMATED_SETTLEMENT | 추정 정산액을 표시함 |
| CAPACITY_FACTOR_SIMPLE | 이용률을 표시함 |
| ZERO_OR_MISSING_DAYS | 계산에 쓴 설비·기간(이번·비교)에 0 기록이나 행 없는 날이 있음 |
| OUT_OF_SCOPE | 보고서는 데이터 기간 안에서만 만들므로 넣지 않는다 |
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from ..query import caveats as cv
from ..query.selection import Period
from .inputs import GenRecord, ReportData
from .period import Window
from .wording import (
    CAVEAT_TEXT,
    FIXED_LIMITS,
    PARTIAL_WEATHER_NOTE,
    ROUNDING_NOTE,
    SOURCE_USES,
    WEATHER_LIMIT,
    short_history_text,
)


@dataclass(frozen=True)
class Usage:
    """caveat 판정 재료."""

    window: Window
    used_rows: tuple[GenRecord, ...]  # 이번·비교 기간에 계산에 쓴 01 행
    zero_or_missing: bool  # 이번·비교 기간의 0 기록·행 누락
    first_days: dict[str, date]  # 대상 설비 첫 기록일
    data_start: date  # 01 전체 첫 기록일(실제 데이터는 README 4행 2023-11-01)
    weather_shown: bool
    irradiance_shown: bool
    settlement_shown: bool = True
    capacity_factor_shown: bool = True


def _late(usage: Usage) -> dict[str, date]:
    return {f: d for f, d in usage.first_days.items() if d > usage.data_start}


def caveat_codes(usage: Usage) -> list[str]:
    period = Period(usage.window.start, usage.window.end)
    late = _late(usage)
    rules = (
        ("UNIT_CORRECTED_2025H1", any(r.unit_corrected for r in usage.used_rows)),
        ("NO_IRRADIANCE_BEFORE_2024_03", cv.no_irradiance_before_2024_03(usage.irradiance_shown, period)),
        ("NO_WEATHER_2026", cv.no_weather_2026(usage.weather_shown, period)),
        ("SHORT_HISTORY_FACILITY", bool(late)),
        ("ESTIMATED_SETTLEMENT", usage.settlement_shown),
        ("CAPACITY_FACTOR_SIMPLE", usage.capacity_factor_shown),
        ("ZERO_OR_MISSING_DAYS", usage.zero_or_missing),
    )
    return [code for code, applies in rules if applies]


def limits(usage: Usage, partial_weather_days: Iterable[date]) -> dict:
    late = _late(usage)
    caveats = [
        {"code": code, "text": short_history_text(late) if code == "SHORT_HISTORY_FACILITY" else CAVEAT_TEXT[code]}
        for code in caveat_codes(usage)
    ]
    fixed = [*FIXED_LIMITS, *([WEATHER_LIMIT] if usage.weather_shown else [])]
    return {
        "caveats": caveats,
        "fixed": fixed,
        "partial_weather_days": sorted(d.isoformat() for d in partial_weather_days),
    }


def footnotes(leading: Iterable[str], partial_weather: bool) -> list[str]:
    return [*leading, *([PARTIAL_WEATHER_NOTE] if partial_weather else []), ROUNDING_NOTE]


def used_prefixes(weather_shown: bool) -> tuple[str, ...]:
    """본문에 쓴 제공 파일 접두어. 00은 설비 이름·본부에 쓴다."""
    return ("00", "01", *(("02",) if weather_shown else ()), "03", "04")


def sources(data: ReportData, weather_shown: bool, attribution: str) -> dict:
    files = [
        {"file": data.file_names[p], "use": SOURCE_USES[p]} for p in used_prefixes(weather_shown) if p in SOURCE_USES
    ]
    return {"files": files, "attribution": attribution}


def calc_files(data: ReportData, weather_shown: bool) -> dict[str, str]:
    names = [data.file_names[p] for p in used_prefixes(weather_shown)]
    return {name: data.file_sha256[name] for name in sorted(names)}
