"""운영보고서 실행 기록(DB app.report_events)과 보고서 저장. 표 정의는 infra/db/app_schema.sql.

실행 기록은 추가만 한다(상태를 고치지 않고 행을 더한다). 한 번의 생성 시도 = attempt_id 하나:
시작(started) → 검증 완료(validated) → 저장 완료(saved) | 실패(failed). 출력(exported)은 따로 남긴다.
저장 완료 기록은 문서 INSERT와 한 연결·한 트랜잭션에 넣는다(BE 전달 자료 2-2절). 나머지는 각자 커밋한다.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Any, Protocol
from uuid import UUID

from .db import connect
from .documents import NewDocument, insert_document, jsonb
from .settings import DBSettings


@dataclass(frozen=True)
class ReportEvent:
    attempt_id: UUID
    event: str  # started | validated | saved | skipped_duplicate | exported | failed
    trigger: str  # manual | backfill | export
    report_kind: str | None = None
    period_start: date | None = None
    report_key: str | None = None
    document_id: int | None = None
    user_id: int | None = None  # 자동(backfill)이면 None
    stage: str | None = None  # failed 일 때 단계
    error_code: str | None = None
    message: str | None = None
    detail: dict[str, Any] | None = None


@dataclass(frozen=True)
class StoredEvent:
    id: int
    attempt_id: UUID
    event: str
    trigger: str
    report_kind: str | None
    period_start: date | None
    report_key: str | None
    document_id: int | None
    stage: str | None
    error_code: str | None
    message: str | None
    detail: dict[str, Any] | None
    occurred_at: datetime


class ReportStore(Protocol):
    def add_event(self, event: ReportEvent) -> None: ...

    def save(self, doc: NewDocument, event: ReportEvent) -> int:
        """문서와 저장 완료 기록(event.document_id 는 비워 둔다)을 한 트랜잭션에. 반환: 문서 id."""
        ...

    def save_auto(self, doc: NewDocument, event: ReportEvent) -> tuple[int, bool]:
        """자동 보고서. 같은 고유 키가 이미 있으면 넣지 않고 기존 문서에 skipped_duplicate 기록.
        반환: (문서 id, 새로 만들었나)."""
        ...

    def events(self, document_id: int) -> list[StoredEvent]:
        """그 문서를 만든 시도의 기록 전부와 그 문서의 출력 기록. 시각 순."""
        ...


_INSERT_EVENT = """
INSERT INTO app.report_events (attempt_id, event, trigger, report_kind, period_start, report_key, document_id,
  user_id, stage, error_code, message, detail)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""
_EVENTS = """
SELECT id, attempt_id, event, trigger, report_kind, period_start, report_key, document_id, stage, error_code,
       message, detail, occurred_at
  FROM app.report_events
 WHERE document_id = %(doc)s
    OR attempt_id IN (SELECT attempt_id FROM app.report_events WHERE document_id = %(doc)s AND event = 'saved')
 ORDER BY occurred_at, id
"""


def insert_event(conn, event: ReportEvent) -> None:  # noqa: ANN001 — psycopg.Connection(지연 import)
    conn.execute(
        _INSERT_EVENT,
        (
            event.attempt_id, event.event, event.trigger, event.report_kind, event.period_start, event.report_key,
            event.document_id, event.user_id, event.stage, event.error_code, event.message, jsonb(event.detail),
        ),
    )  # fmt: skip


def save_report_with_event(conn, doc: NewDocument, event: ReportEvent) -> int:  # noqa: ANN001
    """문서 INSERT + 저장 완료 기록. 호출 쪽이 연 트랜잭션 안에서 부른다(하나가 실패하면 둘 다 되돌린다)."""
    document_id = int(insert_document(conn, doc))
    insert_event(conn, replace(event, document_id=document_id))
    return document_id


_EXISTING_AUTO = "SELECT id FROM app.documents WHERE is_auto AND format = 'report' AND source ->> 'report_key' = %s"


def save_auto_report_with_event(conn, doc: NewDocument, event: ReportEvent) -> tuple[int, bool]:  # noqa: ANN001
    """자동 보고서 INSERT(고유 키가 겹치면 건너뜀) + saved 또는 skipped_duplicate 기록. 한 트랜잭션 안에서 부른다."""
    document_id = insert_document(conn, doc, skip_duplicate_auto=True)
    if document_id is not None:
        insert_event(conn, replace(event, document_id=document_id))
        return document_id, True
    existing = int(conn.execute(_EXISTING_AUTO, (event.report_key,)).fetchone()[0])
    insert_event(conn, replace(event, event="skipped_duplicate", document_id=existing))
    return existing, False


class PgReportStore:
    """watt_app 계정. app.report_events 는 추가·조회만 할 수 있다(app_schema.sql)."""

    def __init__(self, db: DBSettings) -> None:
        self._db = db

    def add_event(self, event: ReportEvent) -> None:
        with connect(self._db) as conn:
            insert_event(conn, event)

    def save(self, doc: NewDocument, event: ReportEvent) -> int:
        with connect(self._db) as conn, conn.transaction():
            return save_report_with_event(conn, doc, event)

    def save_auto(self, doc: NewDocument, event: ReportEvent) -> tuple[int, bool]:
        with connect(self._db) as conn, conn.transaction():
            return save_auto_report_with_event(conn, doc, event)

    def events(self, document_id: int) -> list[StoredEvent]:
        with connect(self._db) as conn:
            rows = conn.execute(_EVENTS, {"doc": document_id}).fetchall()
        return [StoredEvent(*r) for r in rows]
