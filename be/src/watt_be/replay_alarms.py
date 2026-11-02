"""리플레이 알림(WATT_REPLAY_MODE=on)을 알림 화면(A1 요약·A2 목록·A3 상세) 모양으로 읽는다. 데이터 스키마는 읽기만 한다.

- 출처: replay.v_alerts(현재 세대·공개 상한 이하 알림)와 v_alert_days(알림×날짜, 그날 제공 01 근거).
  보고서 알림(report_alerts.py)과 같은 뷰다. 데이터 쪽 읽기 함수가 생기면 그것으로 바꾼다.
- 거르기·정렬·쪽 나눔·지표는 일반 모드와 같은 규칙(alarms.py). 알림이 수십 건이라 한 번 읽고 메모리에서 거른다.
- 감지 시각·감지 근거(replay_reset·replay_advance)·끝 확인 여부는 뷰 값을 그대로 쓴다.
- 상세의 비교 3종(전후·직전 같은 길이·같은 날 다른 설비)은 비운다. 데이터 쪽 비교 함수가 서비스 적재 전체를 읽어
  공개 상한 뒤 자료가 섞이기 때문이다(화면 API 명세 3-5절). 외부 API 대조 알림·수집 출처(sources)도 리플레이에는 없다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol

from .alarms import AlarmFilter, matches, ordered, utc_z
from .catalog import AlertNotFound
from .db import connect
from .report_alerts import ReplayGenerationChanged
from .settings import DBSettings

# 리플레이 근거의 제공 01 상태 코드 → 일반 모드 알림 상세와 같은 이름(데이터 ALERT_API.md 7절). 모르는 코드는 그대로
STATUS_LABEL = {"value": "값 있음", "zero": "0값", "value_missing": "값 결측", "missing_row": "행 없음",
                "before_period": "설비 기간 밖", "after_period": "설비 기간 밖"}  # fmt: skip
LIMITATIONS = ["리플레이 중에는 기간 비교·같은 날 설비 비교를 보이지 않습니다(공개 상한 뒤 자료를 읽지 않기 위해)."]
EMPTY_COMPARISONS = {
    "before_after": {},
    "previous_same_length": {"window_days": None, "segment": None},
    "peers_same_day": {},
}

_ALERTS = """
SELECT generation, alert_id, type, type_label, level, facility_id, facility_name, period_start, period_end,
       affected_days, end_confirmed, observed_fact, next_action, cause_status, detail, detected_at, updated_at,
       detection_basis
  FROM replay.v_alerts
"""
_DAYS = 'SELECT generation, "일자", evidence FROM replay.v_alert_days WHERE alert_id = %(alert_id)s ORDER BY "일자"'


@dataclass(frozen=True)
class ReplayAlert:
    generation: int
    alert_id: str
    type: str
    type_label: str | None
    level: str | None
    facility_id: str | None
    facility_name: str | None
    period_start: date
    period_end: date
    affected_days: int | None
    end_confirmed: bool
    observed_fact: str | None
    next_action: str | None
    cause_status: str | None
    detail: Mapping[str, Any] = field(default_factory=dict)
    detected_at: datetime | None = None
    updated_at: datetime | None = None
    detection_basis: str = "replay_reset"


@dataclass(frozen=True)
class ReplayAlertDay:
    generation: int
    day: date
    evidence: Mapping[str, Any]


class ReplayAlarmSource(Protocol):
    def alerts(self) -> list[ReplayAlert]:
        """현재 세대의 공개된 알림 전부."""
        ...

    def alert_days(self, alert_id: str) -> list[ReplayAlertDay]:
        """알림 하나의 날짜별 근거(날짜 순)."""
        ...


class PgReplayAlarms:
    def __init__(self, db: DBSettings) -> None:
        self._db = db

    def alerts(self) -> list[ReplayAlert]:
        with connect(self._db) as conn:
            rows = conn.execute(_ALERTS).fetchall()
        return [ReplayAlert(int(r[0]), *r[1:14], dict(r[14] or {}), r[15], r[16], str(r[17])) for r in rows]

    def alert_days(self, alert_id: str) -> list[ReplayAlertDay]:
        with connect(self._db) as conn:
            rows = conn.execute(_DAYS, {"alert_id": alert_id}).fetchall()
        return [ReplayAlertDay(int(r[0]), r[1], dict(r[2] or {})) for r in rows]


def check_generation(generations: Iterable[int], expected: int | None) -> None:
    """시계를 읽은 뒤 알림을 읽는 사이에 reset 으로 세대가 바뀌면 섞인 응답을 주지 않는다."""
    other = next((g for g in generations if g != expected), None)
    if other is not None:
        raise ReplayGenerationChanged(f"세대 {expected} → {other}")


def item(a: ReplayAlert) -> dict[str, Any]:
    """리플레이 알림 → A2 항목(alarms.item 과 같은 칸)."""
    return {
        "id": a.alert_id,
        "type": a.type,
        "type_label": a.type_label,
        "level": a.level,
        "facility_id": a.facility_id,
        "facility_name": a.facility_name,
        "period": {"start": a.period_start.isoformat(), "end": a.period_end.isoformat()},
        "affected_days": a.affected_days,
        "end_confirmed": bool(a.end_confirmed),
        "detected_at": utc_z(a.detected_at.isoformat()) if a.detected_at else None,
        "detection_basis": a.detection_basis,
        "updated_at": utc_z(a.updated_at.isoformat()) if a.updated_at else None,
    }


def items(alerts: Iterable[ReplayAlert]) -> list[dict[str, Any]]:
    """A2 항목들, 일반 모드와 같은 순서(끝날 최근 순)."""
    return ordered([item(a) for a in alerts])


def selected(alarm: Mapping[str, Any], flt: AlarmFilter) -> bool:
    """데이터 쪽 목록 필터와 같은 규칙. 기간은 발생 기간과 하루라도 겹치면 포함."""
    period = alarm["period"]
    return (
        (not flt.types or alarm["type"] in flt.types)
        and (not flt.level or alarm["level"] == flt.level)
        and (not flt.facility_ids or alarm["facility_id"] in flt.facility_ids)
        and (flt.start is None or period["end"] >= flt.start.isoformat())
        and (flt.end is None or period["start"] <= flt.end.isoformat())
        and matches(alarm, flt.q)
    )


def _daily(day: ReplayAlertDay) -> dict[str, Any]:
    """그날 근거 → 일반 모드 daily_evidence 의 제공 01 칸(provided). 효율 저하일 근거처럼 상태가 없으면 날짜만."""
    ev = day.evidence
    status = ev.get("status")
    provided = {"status": STATUS_LABEL.get(status, status), "generation_kwh": ev.get("generation_kwh"),
                "raw_generation": ev.get("raw_generation_kwh"), "capacity_kw": ev.get("capacity_kw")}  # fmt: skip
    return {"date": day.day.isoformat(), "provided": provided if status else {}}


def detail(a: ReplayAlert, days: list[ReplayAlertDay]) -> dict[str, Any]:
    """A3 본문(data_basis·data_scope 제외). alarms.detail 과 같은 칸."""
    daily = [_daily(d) for d in days]
    counts = Counter(d["provided"]["status"] for d in daily if d["provided"].get("status"))
    return {
        "alarm": item(a),
        "note": None,
        "facility": {"id": a.facility_id, "name": a.facility_name},
        "affected_dates": [d.day.isoformat() for d in days],
        "summary": {
            "affected_days": a.affected_days,
            "provided_status_counts": dict(counts),
            "cause_status": a.cause_status,
        },  # fmt: skip
        "observed_fact": a.observed_fact,
        "comparison_text": a.detail.get("comparison_text"),
        "next_action": a.next_action,
        "detail": dict(a.detail),
        "daily": daily,
        "sources": [],
        "limitations": list(LIMITATIONS),
        "comparisons": {k: dict(v) for k, v in EMPTY_COMPARISONS.items()},
        "recheck": None,
        "build_id": None,
        "schema_version": None,
    }


def find(alerts: Iterable[ReplayAlert], alert_id: str) -> ReplayAlert:
    found = next((a for a in alerts if a.alert_id == alert_id), None)
    if found is None:
        raise AlertNotFound(alert_id)
    return found
