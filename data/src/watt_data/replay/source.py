"""제공 00~04 → 날짜별 공개 행(리플레이 입력). 파일은 읽기만 하고, 해시를 같이 돌려준다.

- 리플레이 기간은 01의 첫날~마지막 날이다(지원 기간 2023-11-01~2026-08-31과 같다). 02처럼 그보다 앞선 행은 공개하지 않는다.
- 설비 표시 이름은 근거표 생성기와 같은 규칙이다(사업현황_사업명, `(`로 시작하면 발전설비명_원본).
- 00의 설비 기간(기간시작~기간종료)은 행 누락 판정에만 쓴다. 공개 표에는 00을 넣지 않는다(용량 변경 이력 등 뒷날 정보가 있음).
"""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from .. import paths
from ..evidence import low_efficiency as le
from .tables import (
    DAY_COLUMN,
    GENERATION,
    SMP,
    SMP_HOURLY,
    TABLES,
    WEATHER,
    DataTable,
    convert,
    hourly_values,
    row_values,
)


@dataclass(frozen=True)
class Facility:
    facility_id: str
    name: str
    start: date
    end: date

    @property
    def label(self) -> str:
        return f"{self.name}({self.facility_id})"

    def in_period(self, day: date) -> bool:
        return self.start <= day <= self.end


@dataclass(frozen=True)
class GenRow:
    """알림 판정에 쓰는 01 한 행."""

    facility_id: str
    day: date
    generation_kwh: Decimal | None
    capacity_kw: Decimal | None
    unit_flag: str | None  # 단위보정 원문(예: N, Y(÷1000))
    raw_generation_kwh: Decimal | None

    @property
    def unit_corrected(self) -> bool:
        return (self.unit_flag or "").startswith("Y")


@dataclass(frozen=True)
class Provided:
    facilities: tuple[Facility, ...]
    first_day: date
    last_day: date
    sha256: dict[str, str]  # 파일 이름 → SHA-256
    rows: dict[str, dict[date, list[tuple]]]  # 표 이름 → 날짜 → 열 순서 값
    generation: dict[date, dict[str, GenRow]]  # 날짜 → 설비ID → 01 행

    def day_rows(self, table: DataTable, day: date) -> list[tuple]:
        return self.rows[table.name].get(day, [])

    def gen_rows(self, day: date) -> dict[str, GenRow]:
        return self.generation.get(day, {})

    def weather(self, day: date) -> le.Weather | None:
        """그날 02 한 행(효율 저하일 판정용). 행이 없으면 None."""
        rows = self.day_rows(WEATHER, day)
        if len(rows) > 1:
            raise ValueError(f"02에 같은 날짜 행이 둘: {day}")
        return le.weather_from_row(dict(zip(WEATHER.column_names, rows[0], strict=True))) if rows else None


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _facility(record: dict[str, str]) -> Facility:
    name = record["사업현황_사업명"]
    return Facility(
        facility_id=record["설비ID"],
        name=record["발전설비명_원본"] if not name or name.startswith("(") else name,
        start=date.fromisoformat(record["기간시작"]),
        end=date.fromisoformat(record["기간종료"]),
    )


def _gen_row(values: tuple) -> GenRow:
    row = dict(zip(GENERATION.column_names, values, strict=True))
    return GenRow(
        facility_id=row["설비ID"],
        day=row[DAY_COLUMN],
        generation_kwh=row["발전량_kWh"],
        capacity_kw=row["설비용량_kW"],
        unit_flag=row["단위보정"],
        raw_generation_kwh=row["발전량_원본_kWh"],
    )


def load(directory: Path | None = None) -> Provided:
    """제공 폴더(기본: `watt_data.paths` 규칙)에서 00~04를 읽는다."""
    files = paths.provided_files(directory)
    facilities = tuple(sorted((_facility(r) for r in _read(files["00"])), key=lambda f: f.facility_id))
    rows: dict[str, dict[date, list[tuple]]] = {t.name: defaultdict(list) for t in TABLES}
    for table in TABLES:
        if table is SMP_HOURLY:
            continue
        for record in _read(files[table.prefix]):
            day = convert(record.get(DAY_COLUMN), "date")
            rows[table.name][day].append(row_values(table, record))
            if table is SMP:
                rows[SMP_HOURLY.name][day].extend(hourly_values(record))
    generation: dict[date, dict[str, GenRow]] = defaultdict(dict)
    for day, values in rows[GENERATION.name].items():
        for value in values:
            gen = _gen_row(value)
            if gen.facility_id in generation[day]:
                raise ValueError(f"01에 같은 설비·날짜 행이 둘: {gen.facility_id} {day}")
            generation[day][gen.facility_id] = gen
    if not generation:
        raise ValueError("01에 행이 없음")
    return Provided(
        facilities=facilities,
        first_day=min(generation),
        last_day=max(generation),
        sha256={path.name: paths.sha256(path) for path in files.values()},
        rows={name: dict(by_day) for name, by_day in rows.items()},
        generation=dict(generation),
    )
