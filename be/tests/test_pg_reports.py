"""운영보고서 실제 DB 왕복(실행 기록·저장 트랜잭션·알림 스냅샷). make db-app-schema·user-add 와 서비스 적재 지정을 마친 DB 에
watt_app 비밀번호와 등록된 사용자를 줄 때만 돈다. 시험 행은 지우지 못하므로(추가만) 제목에 합성 표시를 남긴다."""

import os
import uuid
from datetime import date

import pytest

from watt_be.catalog import PgDataCatalog
from watt_be.documents import DocumentFilter, NewDocument, PgDocumentStore
from watt_be.report_alerts import EXTERNAL_TYPES, PgReportAlerts
from watt_be.report_store import PgReportStore, ReportEvent
from watt_be.settings import DBSettings
from watt_be.users import PgUserStore

pytestmark = pytest.mark.skipif(
    not (os.environ.get("WATT_TEST_APP_DB_PASSWORD") and os.environ.get("WATT_TEST_USER_LOGIN")),
    reason="WATT_TEST_APP_DB_PASSWORD·WATT_TEST_USER_LOGIN 없음",
)


@pytest.fixture
def db():
    env = os.environ
    return DBSettings(
        host=env.get("WATT_TEST_DB_HOST", "localhost"),
        port=int(env.get("WATT_TEST_DB_PORT", "5432")),
        name=env.get("WATT_TEST_DB_NAME", "watt_local"),
        user="watt_app",
        password=env["WATT_TEST_APP_DB_PASSWORD"],
    )


def report_doc(user, tag):
    return NewDocument(category="report", format="report", report_kind="weekly", title=f"합성 보고서 {tag}",
                       author_user_id=user.id, author_name=user.name, author_team=user.team, data_basis={},
                       source={"type": "report", "report_key": "b" * 64}, body={"syn": True})  # fmt: skip


def test_save_with_event_is_one_transaction(db):
    user = PgUserStore(db).find_active(os.environ["WATT_TEST_USER_LOGIN"])
    assert user is not None and user.id is not None
    store, docs, tag = PgReportStore(db), PgDocumentStore(db), f"syn-{uuid.uuid4()}"
    attempt = uuid.uuid4()
    store.add_event(ReportEvent(attempt, "started", "manual", "weekly", date(2025, 4, 14), user_id=user.id))
    saved = ReportEvent(attempt, "saved", "manual", "weekly", date(2025, 4, 14), "b" * 64, user_id=user.id)
    document_id = store.save(report_doc(user, tag), saved)
    events = store.events(document_id)
    assert [(e.event, e.document_id) for e in events] == [("started", None), ("saved", document_id)]
    assert docs.get(document_id).report_kind == "weekly"

    bad_tag = f"syn-{uuid.uuid4()}"
    broken = ReportEvent(uuid.uuid4(), "saved", "manual", "weekly", report_key="not-a-sha", user_id=user.id)
    with pytest.raises(Exception):  # noqa: B017 — 실행 기록 CHECK 위반(psycopg 오류)
        store.save(report_doc(user, bad_tag), broken)
    assert docs.list(DocumentFilter(user.id, user.team, q=bad_tag)).total == 0  # 문서도 되돌려졌다


def test_alert_snapshot_reads_service_load_without_external_alerts(db):
    snapshot = PgReportAlerts(db).snapshot()
    assert snapshot.source == "monitoring" and snapshot.replay_generation is None
    assert snapshot.load_id == PgDataCatalog(db).latest_dates(date(2026, 8, 31)).load_id
    assert snapshot.days and not {d.type for d in snapshot.days} & set(EXTERNAL_TYPES)
    assert snapshot.rule_version != "unknown"
