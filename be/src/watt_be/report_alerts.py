"""운영보고서에 넘길 알림(watt_data.report.AlertSnapshot)을 DB에서 읽는다. 데이터 스키마는 읽기만 한다(watt_app).

출처는 지금 시계(basis.Clock)를 따른다.
- 리플레이(WATT_REPLAY_MODE=on): replay.v_alert_days 에 v_alerts 의 유형·설비를 붙인다. 뷰는 현재 세대·공개 상한 이하만
  보여 주고, 리플레이 알림에는 외부 API 대조 알림이 처음부터 없다. 종료일 기준 재집계는 data(alert_items)가 한다.
- 비상 경로(off): 서비스 적재의 monitoring.alert_dates(알림-날짜 행)에 alerts.유형코드를 붙이고,
  일별 실적 API 대조 알림(SOURCE_MISMATCH)은 외부 데이터라 뺀다(BE 전달 자료 6절, 어채은 결정 11/01).
읽기 함수가 데이터 쪽(P3-D05)에 생기면 그것으로 바꾼다.
"""

from __future__ import annotations

from typing import Protocol

from watt_data.db import repository
from watt_data.report import AlertDay, AlertSnapshot

from .basis import Clock
from .db import connect
from .settings import DBSettings

EXTERNAL_TYPES = ("SOURCE_MISMATCH",)

_ALERT_DAYS = """
SELECT d."알림ID", a."유형코드", d."설비ID", d."일자"
  FROM monitoring.alert_dates d
  JOIN monitoring.alerts a ON a.load_id = d.load_id AND a."알림ID" = d."알림ID"
 WHERE d.load_id = %(load_id)s AND NOT (a."유형코드" = ANY(%(external)s))
 ORDER BY d."알림ID", d."일자"
"""
# 알림 규칙 버전: 적재가 가리키는 근거 생성 빌드(알림을 만든 규칙·코드가 한 빌드에 묶인다). 데이터 쪽 확정 전 잠정값
_RULE_VERSION = "SELECT evidence_build_id FROM pipeline.loads WHERE load_id = %(load_id)s"
_REPLAY_DAYS = """
SELECT d.alert_id, a.type, a.facility_id, d."일자", d.generation
  FROM replay.v_alert_days d
  JOIN replay.v_alerts a ON a.generation = d.generation AND a.alert_id = d.alert_id
 ORDER BY d.alert_id, d."일자"
"""
REPLAY_RULE_VERSION = "replay"  # 리플레이 알림 규칙 판. 데이터 쪽 확정 전 잠정값(세대는 고유 키에 따로 들어간다)


class ReplayGenerationChanged(Exception):
    """시계를 읽은 뒤 알림을 읽는 사이에 세대가 바뀌었다(reset). 다시 요청하면 된다."""


class ReportAlertSource(Protocol):
    def snapshot(self, clock: Clock) -> AlertSnapshot:
        """한 요청 안에서 고정한 알림 출처와 알림-날짜 행. 비상 경로에서 서비스 적재가 없으면 LoadNotAvailable."""
        ...


class PgReportAlerts:
    def __init__(self, db: DBSettings) -> None:
        self._db = db

    def snapshot(self, clock: Clock) -> AlertSnapshot:
        return self._replay(clock) if clock.replay else self._monitoring()

    def _replay(self, clock: Clock) -> AlertSnapshot:
        with connect(self._db) as conn:
            rows = conn.execute(_REPLAY_DAYS).fetchall()
        if any(int(r[4]) != clock.replay_generation for r in rows):
            raise ReplayGenerationChanged(f"세대 {clock.replay_generation} → {rows[0][4]}")
        days = tuple(AlertDay(str(r[0]), str(r[1]), str(r[2]), r[3]) for r in rows)
        return AlertSnapshot("replay", None, clock.replay_generation, REPLAY_RULE_VERSION, days)

    def _monitoring(self) -> AlertSnapshot:
        with connect(self._db) as conn:
            load_id = str(repository.get_active_load(conn))
            params = {"load_id": load_id, "external": list(EXTERNAL_TYPES)}
            rows = conn.execute(_ALERT_DAYS, params).fetchall()
            rule = conn.execute(_RULE_VERSION, params).fetchone()
        days = tuple(AlertDay(str(r[0]), str(r[1]), str(r[2]), r[3]) for r in rows)
        return AlertSnapshot("monitoring", load_id, None, str(rule[0]) if rule else "unknown", days)
