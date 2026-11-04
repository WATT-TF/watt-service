"""리플레이 알림(WATT_REPLAY_MODE=on)을 알림 화면(A1 요약·A2 목록·A3 상세) 모양으로 읽는다. 데이터 스키마는 읽기만 한다.

- 출처: replay.v_alerts(현재 세대·공개 상한 이하 알림)와 v_alert_days(알림×날짜, 그날 제공 01 근거).
  보고서 알림(report_alerts.py)과 같은 뷰다. 데이터 쪽 읽기 함수가 생기면 그것으로 바꾼다.
- 거르기·정렬·쪽 나눔·지표는 일반 모드와 같은 규칙(alarms.py). 알림이 수십 건이라 한 번 읽고 메모리에서 거른다.
- 감지 시각·감지 근거(replay_reset·replay_advance)·끝 확인 여부는 뷰 값을 그대로 쓴다.
- 상세의 비교 3종(전후·직전 같은 길이·같은 날 다른 설비)은 데이터 쪽 repository.get_replay_alert_comparisons 결과를
  그대로 넣는다. 리플레이 공개 자료(공개 상한 이하)만 읽고, 이후 구간은 상한 뒤 날짜를 빼고 unpublished_days 로 알린다.
  그 함수가 돌려주는 세대·공개 상한이 요청 시계와 다르면 섞인 응답을 주지 않는다(check_comparisons).
- 외부 API 대조 알림·수집 출처(sources)는 리플레이에 없다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol

from watt_data.db import repository

from .alarms import AlarmFilter, matches, ordered, utc_z
from .catalog import AlertNotFound
from .db import connect
from .report_alerts import ReplayGenerationChanged
from .settings import DBSettings

# 리플레이 근거의 제공 01 상태 코드 → 일반 모드 알림 상세와 같은 이름(데이터 ALERT_API.md 7절). 모르는 코드는 그대로
STATUS_LABEL = {"value": "값 있음", "zero": "0값", "value_missing": "값 결측", "missing_row": "행 없음",
                "before_period": "설비 기간 밖", "after_period": "설비 기간 밖"}  # fmt: skip
COMPARISON_KEYS = (
    "before_after",
    "previous_same_length",
    "peers_same_day",
)  # 데이터 결과에서 A3 comparisons 로 옮길 칸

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


@dataclass(frozen=True)
class ReplayComparisons:
    """알림 하나의 비교 3종과, 그 비교를 만든 시점의 세대·공개 상한."""

    generation: int
    public_until: date
    comparisons: Mapping[str, Any]  # COMPARISON_KEYS 세 칸, 데이터 결과 그대로


class ReplayAlarmSource(Protocol):
    def alerts(self) -> list[ReplayAlert]:
        """현재 세대의 공개된 알림 전부."""
        ...

    def alert_days(self, alert_id: str) -> list[ReplayAlertDay]:
        """알림 하나의 날짜별 근거(날짜 순)."""
        ...

    def comparisons(self, alert_id: str) -> ReplayComparisons:
        """알림 하나의 비교 3종(공개 상한 이하 자료). 알림이 없으면 AlertNotFound."""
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

    def comparisons(self, alert_id: str) -> ReplayComparisons:
        # 00 설비 마스터는 데이터 함수가 활성 적재에서 찾고, 리플레이 세대의 00 해시와 대조한다
        with connect(self._db) as conn:
            out = repository.get_replay_alert_comparisons(conn, alert_id)
        return ReplayComparisons(int(out["generation"]), out["public_until"], {k: out[k] for k in COMPARISON_KEYS})


def check_generation(generations: Iterable[int], expected: int | None) -> None:
    """시계를 읽은 뒤 알림을 읽는 사이에 reset 으로 세대가 바뀌면 섞인 응답을 주지 않는다."""
    other = next((g for g in generations if g != expected), None)
    if other is not None:
        raise ReplayGenerationChanged(f"세대 {expected} → {other}")


def check_comparisons(cmp: ReplayComparisons, generation: int | None, public_until: date) -> None:
    """비교를 만든 시점이 요청 시계와 같은지. advance 는 세대를 그대로 두고 공개 상한만 옮기므로 둘 다 본다.

    상한이 다르면 일별 대조표와 비교가 서로 다른 상한으로 만들어진 것이라 세대가 바뀐 때와 같이 409 로 돌려보낸다.
    """
    check_generation((cmp.generation,), generation)
    if cmp.public_until != public_until:
        raise ReplayGenerationChanged(f"공개 상한 {public_until.isoformat()} → {cmp.public_until.isoformat()}")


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


def detail(a: ReplayAlert, days: list[ReplayAlertDay], cmp: ReplayComparisons) -> dict[str, Any]:
    """A3 본문(data_basis·data_scope 제외). alarms.detail 과 같은 칸. 비교 안의 한계 문장은 각 비교의 limitations 에 있다."""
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
        "limitations": [],
        "comparisons": {k: cmp.comparisons[k] for k in COMPARISON_KEYS},
        "recheck": None,
        "build_id": None,
        "schema_version": None,
    }


def find(alerts: Iterable[ReplayAlert], alert_id: str) -> ReplayAlert:
    found = next((a for a in alerts if a.alert_id == alert_id), None)
    if found is None:
        raise AlertNotFound(alert_id)
    return found
