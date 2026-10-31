"""데이터 영역 조회(설비 목록·지표별 마지막 자료일). 데이터 스키마는 읽기만 한다(watt_app).

서비스가 읽는 적재는 pipeline.active_load 가 정하고, 검증(VALIDATED)·검토(REVIEWED)를 통과한 것만 쓴다.
조건은 watt_data.db.repository.get_active_load(main #60)와 같다. 이 브랜치가 main 위로 올라가면 그 함수로 바꾼다.
열 이름은 원본 그대로 한글이다(data/db/schema.sql).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

from .db import connect
from .settings import DBSettings


class LoadNotAvailable(RuntimeError):
    """서비스 적재가 없거나 검증·검토 전."""


@dataclass(frozen=True)
class Facility:
    facility_id: str
    name: str  # 표시명(대응표), 없으면 원본명
    region: str  # 발전본부(원본 값)
    capacity_kw: float | None  # 상한 날까지 마지막으로 기록된 01 설비용량
    data_start: date | None  # 상한 날까지 01에 행이 있는 첫날·마지막 날
    data_end: date | None


@dataclass(frozen=True)
class LatestDates:
    """지표별 마지막 자료일(상한 날까지)과 그것을 읽은 적재."""

    load_id: str
    generation: date | None
    smp: date | None
    weather: date | None


class DataCatalog(Protocol):
    def facilities(self, until: date) -> list[Facility]: ...

    def latest_dates(self, until: date) -> LatestDates: ...


_ACTIVE = """
SELECT a.load_id FROM pipeline.active_load a JOIN pipeline.loads l USING (load_id)
 WHERE a.slot = 'service' AND l.status = 'VALIDATED' AND l.upstream_quality = 'REVIEWED'
"""

_FACILITIES = """
SELECT f."설비ID", coalesce(c."표시명", f."발전설비명_원본"), f."발전본부", cap."설비용량_kW", span.first_day, span.last_day
  FROM provided.facilities f
  LEFT JOIN metadata.facility_crosswalk c ON c.load_id = f.load_id AND c."설비ID" = f."설비ID"
  LEFT JOIN LATERAL (
    SELECT min(g."일자") AS first_day, max(g."일자") AS last_day FROM provided.generation_daily g
     WHERE g.load_id = f.load_id AND g."설비ID" = f."설비ID" AND g."일자" <= %(until)s) span ON true
  LEFT JOIN LATERAL (
    SELECT g."설비용량_kW" FROM provided.generation_daily g
     WHERE g.load_id = f.load_id AND g."설비ID" = f."설비ID" AND g."일자" <= %(until)s AND g."설비용량_kW" IS NOT NULL
     ORDER BY g."일자" DESC LIMIT 1) cap ON true
 WHERE f.load_id = %(load_id)s
 ORDER BY f.row_key
"""

_LATEST = """
SELECT (SELECT max("일자") FROM provided.generation_daily WHERE load_id = %(load_id)s AND "일자" <= %(until)s),
       (SELECT max("일자") FROM provided.smp_daily WHERE load_id = %(load_id)s AND "일자" <= %(until)s),
       (SELECT max("일자") FROM provided.weather_daily WHERE load_id = %(load_id)s AND "일자" <= %(until)s)
"""


def _number(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


class PgDataCatalog:
    def __init__(self, db: DBSettings) -> None:
        self._db = db

    def _active(self, conn) -> str:  # noqa: ANN001 — psycopg.Connection(지연 import)
        row = conn.execute(_ACTIVE).fetchone()
        if row is None:
            raise LoadNotAvailable("서비스 적재가 지정되지 않았거나 검증·검토 전입니다")
        return str(row[0])

    def facilities(self, until: date) -> list[Facility]:
        with connect(self._db) as conn:
            params = {"load_id": self._active(conn), "until": until}
            rows = conn.execute(_FACILITIES, params).fetchall()
        return [Facility(r[0], r[1], r[2], _number(r[3]), r[4], r[5]) for r in rows]

    def latest_dates(self, until: date) -> LatestDates:
        with connect(self._db) as conn:
            load_id = self._active(conn)
            row = conn.execute(_LATEST, {"load_id": load_id, "until": until}).fetchone()
        return LatestDates(load_id, *row)
