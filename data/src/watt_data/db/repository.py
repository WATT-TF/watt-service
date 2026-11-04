"""서버용 PostgreSQL 조회 어댑터(psycopg 3). 파일 기반 함수와 같은 JSON을 돌려준다.

- 응답 형식·자료형은 watt_data.evidence.alert_query / alert_compare 와 data/evidence/ALERT_API.md 계약을 그대로 따른다.
  응답 조립 함수(list_from_store·detail_from_store·period_from·facility_from)를 그대로 쓰고,
  이 모듈은 DB에서 같은 입력(알림·근거·대응표·build_info·제공 00·01)을 읽어 넘기기만 한다.
- load_id: 적재 식별자(pipeline.loads). 응답의 build_id는 근거 생성 식별자(evidence_build_id)로 ALERT_API.md와 같다.
- 알림 상세 근거는 monitoring.alert_dates(알림의 해당일자)로만 조인한다. 시작~종료 전체를 가져오지 않는다.
- 최신 폴더·최신 적재를 자동 선택하지 않는다. 서비스는 get_active_load()가 준 load_id를 요청 동안 유지한다.

오류(서버 응답 제안): AlertNotFoundError 404 / ValueError 400 / LoadNotAvailableError 503 /
EvidenceIntegrityError 500 / InputMismatchError 503 / ReplayNotInitializedError 503

운영보고서: get_replay_report_alerts(conn) → 리플레이 기준일 + build_report_body(alerts=…)에 넘길 스냅샷.
홈 요약: get_dashboard_summary(conn, mode=, day=, load_id=) → 전일 SMP·기상 카드(DashboardRequestError 422).
SMP 현황: get_smp_overview(conn, mode=, smp_kind=, start=, end=, facility_ids=, load_id=) → 기간 SMP 화면(SmpOverviewRequestError 422).
리플레이 알림 상세 비교: get_replay_alert_comparisons(conn, alert_id, load_id=, before_after_days=7) → 공개 상한 이하로 만든 비교 3종.

백엔드: `from watt_data.db import repository`. 공개 이름은 __all__ 이다(오류 클래스 포함).
"""

from watt_data.evidence.alert_compare import (  # noqa: E402
    INPUT_FILES,
    InputMismatchError,
    check_days,
    facility_from,
    period_from,
)
from watt_data.evidence.alert_query import (
    AlertNotFoundError,
    EvidenceIntegrityError,
    check_filters,  # noqa: E402,F401
    detail_from_store,
    list_from_store,
)
from watt_data.evidence.provided import index_daily, index_master  # noqa: E402

# 홈 요약(전일 SMP·기상, P3-D06). 구현은 home_summary.py
from .home_summary import DashboardRequestError, get_dashboard_summary  # noqa: E402

# 리플레이 알림 상세 비교 3종(P3-D08). 구현은 replay_compare.py
from .replay_compare import get_replay_alert_comparisons  # noqa: E402

# 운영보고서용 리플레이 알림 스냅샷(P3-D05). 구현은 report_alerts.py
from .report_alerts import (  # noqa: E402
    ReplayNotInitializedError,
    ReplayReportAlerts,
    get_replay_report_alerts,
    monitoring_load_supports_report,
)

# SMP 현황(기간 요약·추이·정산시간별·추정 정산액). 구현은 smp_overview.py, 계산은 smp_stats.py
from .smp_overview import SmpOverviewRequestError, get_smp_overview  # noqa: E402

__all__ = [
    "AlertNotFoundError",
    "DashboardRequestError",
    "EvidenceIntegrityError",
    "InputMismatchError",
    "LoadNotAvailableError",
    "ReplayNotInitializedError",
    "ReplayReportAlerts",
    "SmpOverviewRequestError",
    "get_active_load",
    "get_alert_detail",
    "get_alert_facility_comparison",
    "get_alert_list",
    "get_alert_period_comparison",
    "get_dashboard_summary",
    "get_replay_alert_comparisons",
    "get_replay_report_alerts",
    "get_smp_overview",
    "monitoring_load_supports_report",
    "require_load",
]


class LoadNotAvailableError(RuntimeError):
    """적재가 없거나, 검증(VALIDATED)·검토(REVIEWED)를 통과하지 않았거나, 서비스 적재가 지정되지 않음."""


class _Store:
    """응답 조립 함수가 읽는 속성만 가진 저장소: build_id, info, alerts, by_id, crosswalk, daily."""

    def __init__(self, build_id, info, alerts, crosswalk, daily=None):
        self.build_id, self.info, self.alerts, self.crosswalk = build_id, info, alerts, crosswalk
        self.by_id = {a["알림ID"]: a for a in alerts}
        self.daily = daily or {}

    def with_daily(self, daily):
        return _Store(self.build_id, self.info, self.alerts, self.crosswalk, daily)


_BASE, _INPUTS = {}, {}  # load_id → 읽은 결과. 적재는 바뀌지 않으므로(같은 load_id = 같은 내용) 재사용한다.


def _one(conn, sql, params):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def _all(conn, sql, params):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def require_load(conn, load_id, require_reviewed=True):
    """적재 상태 확인. 반환: (evidence_build_id, source_build_info, manifest)."""
    row = _one(
        conn,
        "SELECT status, upstream_quality, evidence_build_id, source_build_info, manifest "
        "FROM pipeline.loads WHERE load_id=%s",
        (load_id,),
    )
    if row is None or row[0] != "VALIDATED":
        raise LoadNotAvailableError(f"검증된 적재가 아님: {load_id}")
    if require_reviewed and row[1] != "REVIEWED":
        raise LoadNotAvailableError(f"상류 데이터 품질 검토가 필요함: {load_id}")
    if row[3].get("build_id") != row[2]:
        raise LoadNotAvailableError(f"pipeline.loads의 evidence_build_id와 build_info가 다름: {load_id}")
    return row[2], row[3], row[4]


def get_active_load(conn):
    row = _one(conn, "SELECT load_id FROM pipeline.active_load WHERE slot='service'", ())
    if row is None:
        raise LoadNotAvailableError("서비스 적재가 지정되지 않음")
    require_load(conn, row[0])
    return row[0]


def _base(conn, load_id, meta):
    if load_id not in _BASE:
        ebid, info, _ = meta
        alerts = [
            r[0]
            for r in _all(conn, 'SELECT raw_record FROM monitoring.alerts WHERE load_id=%s ORDER BY "순번"', (load_id,))
        ]
        crosswalk = {
            r[0]["설비ID"]: r[0]
            for r in _all(conn, "SELECT raw_record FROM metadata.facility_crosswalk WHERE load_id=%s", (load_id,))
        }
        _BASE[load_id] = _Store(ebid, info, alerts, crosswalk)
    return _BASE[load_id]


def _daily_for_alert(conn, load_id, store, alert_id):
    """알림 해당일자(monitoring.alert_dates)로만 근거를 조인한다."""
    a = store.by_id[alert_id]
    rows = _all(
        conn,
        '''SELECT d."일자"::text, e.raw_record FROM monitoring.alert_dates d
        LEFT JOIN metadata.gen_evidence_daily e
          ON e.load_id=d.load_id AND e.facility_id=d."설비ID" AND e.date=d."일자"
        WHERE d.load_id=%s AND d."알림ID"=%s ORDER BY d."순번"''',
        (load_id, alert_id),
    )
    if [r[0] for r in rows] != list(a["해당일자"]):
        raise EvidenceIntegrityError(f"{alert_id}: DB 해당일자 연결표가 알림의 해당일자와 다름")
    return {(a["설비ID"], d): rec for d, rec in rows if rec is not None}


def _inputs(conn, load_id, meta):
    """제공 00·01을 원래 CSV 문자열(raw_record)로 복원. input_check는 적재 manifest와 build_info.inputs 대조."""
    if load_id not in _INPUTS:
        _, info, manifest = meta
        sha = {m["file"]: m["sha256"] for m in manifest}
        check = {}
        for name in INPUT_FILES:
            rec = (info.get("inputs") or {}).get(name)
            if rec is None or name not in sha:
                raise InputMismatchError(f"{name}: 적재 manifest 또는 build_info.inputs에 해시 없음")
            if sha[name] != rec["sha256"]:
                raise InputMismatchError(f"{name} 해시가 근거 생성 때와 다름")
            check[name] = {"sha256": sha[name], "matches_build": True}
        master = index_master(
            [r[0] for r in _all(conn, "SELECT raw_record FROM provided.facilities WHERE load_id=%s", (load_id,))]
        )
        f01 = index_daily(
            [r[0] for r in _all(conn, "SELECT raw_record FROM provided.generation_daily WHERE load_id=%s", (load_id,))]
        )
        _INPUTS[load_id] = (master, f01, check)
    return _INPUTS[load_id]


def get_alert_list(conn, load_id, filters=None, require_reviewed=True):
    filters = check_filters(filters)
    meta = require_load(conn, load_id, require_reviewed)
    return list_from_store(_base(conn, load_id, meta), filters)


def get_alert_detail(conn, load_id, alert_id, require_reviewed=True):
    meta = require_load(conn, load_id, require_reviewed)
    st = _base(conn, load_id, meta)
    if alert_id not in st.by_id:
        raise AlertNotFoundError(alert_id)
    return detail_from_store(st.with_daily(_daily_for_alert(conn, load_id, st, alert_id)), alert_id)


def get_alert_period_comparison(conn, load_id, alert_id, days=7, require_reviewed=True):
    check_days(days)
    meta = require_load(conn, load_id, require_reviewed)
    st = _base(conn, load_id, meta)
    if alert_id not in st.by_id:
        raise AlertNotFoundError(alert_id)
    master, f01, check = _inputs(conn, load_id, meta)
    return period_from(st, master, f01, check, alert_id, days)


def get_alert_facility_comparison(conn, load_id, alert_id, require_reviewed=True):
    meta = require_load(conn, load_id, require_reviewed)
    st = _base(conn, load_id, meta)
    if alert_id not in st.by_id:
        raise AlertNotFoundError(alert_id)
    master, f01, check = _inputs(conn, load_id, meta)
    return facility_from(st, master, f01, check, alert_id)
