"""데이터 영역 조회(설비 목록·지표별 마지막 자료일·알림). 데이터 스키마는 읽기만 한다(watt_app).

서비스가 읽는 적재는 데이터 쪽 watt_data.db.repository.get_active_load 가 정한다(active_load, 검증·검토 통과분).
알림 목록·상세·비교는 같은 모듈의 get_alert_* 결과(data/evidence/ALERT_API.md) 그대로다. 한 요청은 한 적재만 읽는다.
열 이름은 원본 그대로 한글이다(data/db/schema.sql).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Protocol

from watt_data.db import home_summary, repository

from .db import connect
from .settings import DBSettings

LoadNotAvailable = repository.LoadNotAvailableError  # 서비스 적재가 없거나 검증·검토 전
AlertNotFound = repository.AlertNotFoundError
AlertFilterError = ValueError  # 데이터 쪽이 모르는 필터 키·값
ReplayNotInitialized = home_summary.ReplayNotInitializedError  # 리플레이 시계 없음(reset 전)
DashboardRequestError = home_summary.DashboardRequestError  # 공개 상한 뒤 날짜(code = out_of_range)
SmpOverviewRequestError = repository.SmpOverviewRequestError  # 422(code = out_of_range·bad_period·unknown_facility)
BEFORE_AFTER_DAYS = 7  # 전후 비교 구간 일수(ALERT_API.md 기본값)
MAX_COMPARE_DAYS = 31  # 데이터 쪽 비교 함수가 받는 최대 일수


@dataclass(frozen=True)
class Facility:
    facility_id: str
    name: str  # 표시명(대응표), 없으면 원본명
    region: str  # 발전본부(원본 값)
    capacity_kw: float | None  # 상한 날까지 마지막으로 기록된 01 설비용량
    data_start: date | None  # 상한 날까지 01에 행이 있는 첫날·마지막 날
    data_end: date | None
    capacity_date: date | None = None  # 용량을 읽은 날(없으면 첫 기록일). 보고서 capacity_record_date 와 같은 규칙


@dataclass(frozen=True)
class LatestDates:
    """지표별 마지막 자료일(상한 날까지)과 그것을 읽은 적재."""

    load_id: str
    generation: date | None
    smp: date | None
    weather: date | None


@dataclass(frozen=True)
class AlertBundle:
    """알림 상세 화면(A3) 한 번에 필요한 것. 모두 같은 적재에서 읽었다."""

    load_id: str
    generated_at: str  # 근거 생성 시각(목록·상세 공통 generated_at)
    detail: dict[str, Any]
    before_after: dict[str, Any]  # 전후 BEFORE_AFTER_DAYS일 비교
    same_length: dict[str, Any]  # 사건과 같은 길이로 잡은 전후 비교(직전 구간을 쓴다)
    peers: dict[str, Any]  # 같은 날 다른 설비


class DataCatalog(Protocol):
    def facilities(self, until: date) -> list[Facility]: ...

    def latest_dates(self, until: date) -> LatestDates: ...

    def alert_detail(self, alert_id: str) -> tuple[str, dict[str, Any]]:
        """(load_id, 알림 상세). 없으면 AlertNotFound."""
        ...

    def alerts(self, filters: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
        """(load_id, 알림 목록). filters 는 get_alert_list 키(type·level·facility_id·start·end). 모르는 키는 AlertFilterError."""
        ...

    def alert_bundle(self, alert_id: str) -> AlertBundle:
        """상세 + 비교 3종. 없으면 AlertNotFound."""
        ...

    def dashboard_summary(self, mode: str, day: date | None) -> dict[str, Any]:
        """홈 요약(전일 SMP·기상, 계약 모양 그대로). mode = replay | normal(비상 경로, 활성 적재본)."""
        ...

    def smp_overview(
        self, mode: str, smp_kind: str, start: date | None, end: date | None, facility_ids: list[str] | None
    ) -> dict[str, Any]:
        """SMP 현황(기간 요약·추이·정산시간별·추정 정산액, 계약 모양 그대로). mode 는 dashboard_summary 와 같다."""
        ...


_FACILITIES = """
SELECT f."설비ID", coalesce(c."표시명", f."발전설비명_원본"), f."발전본부", cap."설비용량_kW", span.first_day, span.last_day,
       coalesce(cap."일자", span.first_day)
  FROM provided.facilities f
  LEFT JOIN metadata.facility_crosswalk c ON c.load_id = f.load_id AND c."설비ID" = f."설비ID"
  LEFT JOIN LATERAL (
    SELECT min(g."일자") AS first_day, max(g."일자") AS last_day FROM provided.generation_daily g
     WHERE g.load_id = f.load_id AND g."설비ID" = f."설비ID" AND g."일자" <= %(until)s) span ON true
  LEFT JOIN LATERAL (
    SELECT g."설비용량_kW", g."일자" FROM provided.generation_daily g
     WHERE g.load_id = f.load_id AND g."설비ID" = f."설비ID" AND g."일자" <= %(until)s AND g."설비용량_kW" IS NOT NULL
     ORDER BY g."일자" DESC LIMIT 1) cap ON true
 WHERE f.load_id = %(load_id)s AND span.first_day IS NOT NULL  -- 상한 날까지 첫 기록이 있는 설비만(보고서와 같은 규칙)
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
        return str(repository.get_active_load(conn))

    def facilities(self, until: date) -> list[Facility]:
        with connect(self._db) as conn:
            params = {"load_id": self._active(conn), "until": until}
            rows = conn.execute(_FACILITIES, params).fetchall()
        return [Facility(r[0], r[1], r[2], _number(r[3]), r[4], r[5], r[6]) for r in rows]

    def latest_dates(self, until: date) -> LatestDates:
        with connect(self._db) as conn:
            load_id = self._active(conn)
            row = conn.execute(_LATEST, {"load_id": load_id, "until": until}).fetchone()
        return LatestDates(load_id, *row)

    def alert_detail(self, alert_id: str) -> tuple[str, dict[str, Any]]:
        with connect(self._db) as conn:
            load_id = self._active(conn)
            return load_id, repository.get_alert_detail(conn, load_id, alert_id)

    def alerts(self, filters: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
        with connect(self._db) as conn:
            load_id = self._active(conn)
            return load_id, repository.get_alert_list(conn, load_id, dict(filters))

    def alert_bundle(self, alert_id: str) -> AlertBundle:
        with connect(self._db) as conn:
            load_id = self._active(conn)
            detail = repository.get_alert_detail(conn, load_id, alert_id)
            period = detail["period"]
            days = (date.fromisoformat(period["end"]) - date.fromisoformat(period["start"])).days + 1
            span = min(max(days, 1), MAX_COMPARE_DAYS)  # 사건 달력 일수(31일 넘으면 31일)
            return AlertBundle(
                load_id,
                str(detail.get("generated_at")),
                detail,
                repository.get_alert_period_comparison(conn, load_id, alert_id, BEFORE_AFTER_DAYS),
                repository.get_alert_period_comparison(conn, load_id, alert_id, span),
                repository.get_alert_facility_comparison(conn, load_id, alert_id),
            )

    def dashboard_summary(self, mode: str, day: date | None) -> dict[str, Any]:
        with connect(self._db) as conn:
            load_id = self._active(conn) if mode == "normal" else None
            return home_summary.get_dashboard_summary(conn, mode=mode, day=day, load_id=load_id)

    def smp_overview(
        self, mode: str, smp_kind: str, start: date | None, end: date | None, facility_ids: list[str] | None
    ) -> dict[str, Any]:
        with connect(self._db) as conn:
            load_id = self._active(conn) if mode == "normal" else None
            return repository.get_smp_overview(
                conn, mode=mode, smp_kind=smp_kind, start=start, end=end, facility_ids=facility_ids, load_id=load_id
            )
