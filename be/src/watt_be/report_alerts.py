"""운영보고서에 넘길 알림(watt_data.report.AlertSnapshot)을 DB에서 읽는다. 데이터 스키마는 읽기만 한다(watt_app).

비상 경로(WATT_REPLAY_MODE=off)는 서비스 적재의 monitoring.alert_dates(알림-날짜 행)에 alerts.유형코드를 붙인다.
일별 실적 API 대조 알림(SOURCE_MISMATCH)은 외부 데이터라 보고서에 넣지 않는다(BE 전달 자료 6절, 어채은 결정 11/01).
리플레이 출처(replay.v_alert_days)는 공용 replay 설치 뒤 붙이고, 읽기 함수가 데이터 쪽(P3-D05)에 생기면 그것으로 바꾼다.
"""

from __future__ import annotations

from typing import Protocol

from watt_data.db import repository
from watt_data.report import AlertDay, AlertSnapshot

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


class ReportAlertSource(Protocol):
    def snapshot(self) -> AlertSnapshot:
        """한 요청 안에서 고정한 알림 출처와 알림-날짜 행. 서비스 적재가 없으면 LoadNotAvailable."""
        ...


class PgReportAlerts:
    def __init__(self, db: DBSettings) -> None:
        self._db = db

    def snapshot(self) -> AlertSnapshot:
        with connect(self._db) as conn:
            load_id = str(repository.get_active_load(conn))
            params = {"load_id": load_id, "external": list(EXTERNAL_TYPES)}
            rows = conn.execute(_ALERT_DAYS, params).fetchall()
            rule = conn.execute(_RULE_VERSION, params).fetchone()
        days = tuple(AlertDay(str(r[0]), str(r[1]), str(r[2]), r[3]) for r in rows)
        return AlertSnapshot("monitoring", load_id, None, str(rule[0]) if rule else "unknown", days)
