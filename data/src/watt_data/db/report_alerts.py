"""운영보고서용 리플레이 알림 읽기 — `build_report_body(alerts=…)`에 넘길 스냅샷(P3-D05).

- `replay.v_clock`·`v_alert_days`·`v_alerts`를 **SQL 문 하나**로 읽는다. 한 문장은 한 시점의 자료만 보므로
  읽는 도중 리플레이가 진행돼도 세대·공개 상한·알림 날짜가 섞이지 않는다.
- 공개 상한 이하 알림-날짜를 모두 돌려준다. 보고서 종료일로 자르고 끝날·일수를 다시 세는 일은
  `watt_data.report.alerts`가 한다(리플레이가 진행되면 `replay.alerts`의 끝날·일수·문장이 덮어써지므로).
- `build_report_body`의 `as_of`에는 돌려준 `as_of_date`를 넘긴다(공개 상한 = `as_of_date - 1`).
- 리플레이는 외부 데이터 대조 알림(SOURCE_MISMATCH)을 만들지 않는다(표 유형 제약에도 없다).

watt_app·watt_readonly는 뷰만 읽을 수 있고, 이 함수도 뷰만 읽는다. psycopg 연결은 호출 쪽이 넘긴다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from watt_data.evidence.alert_query import EvidenceIntegrityError

if TYPE_CHECKING:  # 실행 때는 함수 안에서 불러온다(아래 get_replay_report_alerts)
    from watt_data.report import AlertSnapshot

SQL = (
    'SELECT c.replay_generation, c.as_of_date, c.public_until, d.alert_id, a.type, a.facility_id, d."일자"\n'
    "  FROM replay.v_clock c\n"
    "  LEFT JOIN replay.v_alert_days d ON d.generation = c.replay_generation\n"
    "  LEFT JOIN replay.v_alerts a ON a.generation = d.generation AND a.alert_id = d.alert_id\n"
    ' ORDER BY d."일자", d.alert_id'
)


class ReplayNotInitializedError(RuntimeError):
    """리플레이 시계가 없음(reset 전). 서버는 503으로 돌려준다."""


@dataclass(frozen=True)
class ReplayReportAlerts:
    """한 시점의 리플레이 기준일과 알림 스냅샷."""

    as_of_date: date  # build_report_body(as_of=…)에 넘긴다
    public_until: date
    snapshot: AlertSnapshot


def get_replay_report_alerts(conn) -> ReplayReportAlerts:
    # watt_data.report는 watt_contracts·jsonschema까지 불러온다. repository를 import만 하는 곳
    # (pg16_check.sh 9단계처럼 psycopg만 있는 환경)이 깨지지 않게 여기서 불러온다
    from watt_data.report import ALERT_RULE_VERSION, AlertDay, AlertSnapshot

    with conn.cursor() as cur:
        cur.execute(SQL, ())
        rows = cur.fetchall()
    if not rows:
        raise ReplayNotInitializedError("리플레이가 초기화되지 않음(replay.v_clock 없음)")
    generation, as_of_date, public_until = rows[0][:3]
    days = []
    for _, _, _, alert_id, kind, facility_id, day in rows:
        if alert_id is None:  # 알림이 하나도 없으면 시계만 한 줄
            continue
        if kind is None:
            raise EvidenceIntegrityError(f"알림-날짜에 맞는 알림이 없음: {alert_id} {day}")
        days.append(AlertDay(alert_id, kind, facility_id, day))
    snapshot = AlertSnapshot("replay", None, generation, ALERT_RULE_VERSION, tuple(days))
    return ReplayReportAlerts(as_of_date, public_until, snapshot)


def monitoring_load_supports_report(source_build_info) -> bool:
    """비상 경로 적재본의 알림이 보고서 알림 규칙(`ALERT_RULE_VERSION`: 효율 저하일 규칙 포함)으로 만들어졌는가.

    근거 빌드 `build_info.json`의 `low_efficiency.rule_version`이 지금 판정 규칙(`evidence.low_efficiency.RULE_VERSION`)과
    같아야 한다. #63 전 근거 빌드에는 이 키가 없다. 그런 적재본으로 보고서를 만들면 효율 저하일을 판정하지 않았는데
    "적용 · 0건"으로 나오므로 be는 만들지 않는다(503). `source_build_info`는 `require_load()`가 돌려주는 두 번째 값이다.
    리플레이 경로는 이 확인이 필요 없다(리플레이가 같은 판정 함수로 알림을 만든다).
    """
    from watt_data.evidence.low_efficiency import RULE_VERSION  # 무거운 import는 함수 안에서(모듈 주석 참고)

    low_efficiency = (source_build_info or {}).get("low_efficiency") or {}
    return low_efficiency.get("rule_version") == RULE_VERSION
