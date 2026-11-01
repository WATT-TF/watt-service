"""질의 이력 저장소(DB app.qa_history). 표 정의는 infra/db/app_schema.sql.

라우터는 HistoryStore 인터페이스만 본다. 테스트는 가짜 저장소로 바꿔 끼운다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from .db import connect
from .settings import DBSettings
from .users import User


@dataclass(frozen=True)
class QaRecord:
    """/api/ask 한 번. answer와 error_code 중 하나만 채운다. user 는 요청한 사람(그 시점 이름·소속)."""

    query_id: str
    question: str
    user: User
    auth_method: str  # session(로그인) | dev(로그인 없이 개발용 사용자)
    answer_schema: str
    elapsed_ms: int
    ext_llm_model: str
    answer: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    scope: dict[str, Any] | None = None  # 상세 검색 설비·기간(Q1)
    ref_docs: list[dict[str, Any]] | None = None  # 선택 문서(Q1 references, 최대 3건)
    run_log: dict[str, Any] | None = None  # X06 로그 레코드. AgentPort가 넘기면 채운다

    @property
    def status(self) -> str | None:
        return self.answer.get("status") if self.answer else None

    @property
    def meta(self) -> dict[str, Any]:
        return (self.answer or {}).get("meta") or {}


@dataclass(frozen=True)
class StoredRecord:
    id: int
    created_at: datetime
    query_id: str
    question: str
    status: str | None
    error_code: str | None
    model: str | None
    ext_llm_model: str | None
    elapsed_ms: int
    user_login: str
    user_name: str
    user_team: str | None
    auth_method: str
    answer: dict[str, Any] | None = field(default=None)
    error_message: str | None = None
    scope: dict[str, Any] | None = None
    ref_docs: list[dict[str, Any]] | None = None
    document_ids: tuple[str, ...] = ()  # 이 질의로 만든 스크랩·보고서(지운 것 제외)
    answer_summary: str | None = None


class HistoryStore(Protocol):
    def save(self, record: QaRecord) -> int:
        """저장하고 이력 id를 돌려준다."""
        ...

    def recent(self, limit: int) -> list[StoredRecord]: ...

    def get(self, history_id: int) -> StoredRecord | None: ...

    def find_query(self, query_id: str) -> StoredRecord | None:
        """query_id 의 마지막 기록(답·조건·선택 문서·만든 문서 포함)."""
        ...

    def recent_queries(self, user_login: str | None, limit: int) -> list[StoredRecord]:
        """최근 질의(답 요약 포함). user_login 이 있으면 그 사람 것만."""
        ...

    def ping(self) -> None:
        """연결 확인. 실패하면 예외."""
        ...


def scopes_of(store: HistoryStore, query_ids: list[str]) -> list[dict[str, Any] | None]:
    """질의마다 저장된 조건(scope). 기록이 없거나 조건 없이 물은 질의는 None."""
    rows = [store.find_query(q) for q in query_ids]
    return [row.scope if row is not None else None for row in rows]


_COLUMNS = (
    "id, created_at, query_id, question, status, error_code, model, ext_llm_model, elapsed_ms,"
    " user_login, user_name, user_team, auth_method"
)
# 이 질의를 source.query_ids 에 가진 문서(지운 것 제외). documents_source_idx(GIN)를 탄다
_DOCUMENT_IDS = (
    "ARRAY(SELECT 'doc_' || d.id FROM app.documents d"
    " WHERE d.source @> jsonb_build_object('query_ids', jsonb_build_array(h.query_id))"
    " AND d.deleted_at IS NULL ORDER BY d.id)"
)


def _json(value: Any):  # noqa: ANN202 — psycopg Jsonb(지연 import)
    from psycopg.types.json import Jsonb

    return Jsonb(value) if value is not None else None


class PgHistoryStore:
    """watt_app 계정(db.connect). 이 계정은 이력을 추가·조회만 할 수 있다(app_schema.sql)."""

    def __init__(self, db: DBSettings) -> None:
        self._db = db

    def save(self, record: QaRecord) -> int:
        from psycopg.types.json import Jsonb

        meta = record.meta
        with connect(self._db) as conn:
            row = conn.execute(
                """
                INSERT INTO app.qa_history (query_id, question, user_id, user_login, user_name, user_team, auth_method,
                  status, error_code, error_message, answer, answer_schema, model, prompt_version, ext_llm_model,
                  tool_calls, validation, elapsed_ms, scope, ref_docs, run_log)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    record.query_id,
                    record.question,
                    record.user.id,
                    record.user.login_id,
                    record.user.name,
                    record.user.team,
                    record.auth_method,
                    record.status,
                    record.error_code,
                    record.error_message,
                    Jsonb(record.answer) if record.answer is not None else None,
                    record.answer_schema,
                    meta.get("model"),
                    meta.get("prompt_version"),
                    record.ext_llm_model or None,
                    Jsonb(record.tool_calls) if record.tool_calls is not None else None,
                    Jsonb(record.answer["validation"]) if record.answer and "validation" in record.answer else None,
                    record.elapsed_ms,
                    _json(record.scope),
                    _json(record.ref_docs),
                    _json(record.run_log),
                ),
            ).fetchone()
        return int(row[0])

    def recent(self, limit: int) -> list[StoredRecord]:
        with connect(self._db) as conn:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM app.qa_history ORDER BY id DESC LIMIT %s",  # noqa: S608
                (limit,),
            ).fetchall()
        return [StoredRecord(*row) for row in rows]

    def get(self, history_id: int) -> StoredRecord | None:
        with connect(self._db) as conn:
            row = conn.execute(
                f"SELECT {_COLUMNS}, answer FROM app.qa_history WHERE id = %s",  # noqa: S608
                (history_id,),
            ).fetchone()
        return StoredRecord(*row) if row else None

    def find_query(self, query_id: str) -> StoredRecord | None:
        with connect(self._db) as conn:
            row = conn.execute(
                f"SELECT {_COLUMNS}, answer, error_message, scope, ref_docs, {_DOCUMENT_IDS}"  # noqa: S608
                " FROM app.qa_history h WHERE query_id = %s ORDER BY id DESC LIMIT 1",
                (query_id,),
            ).fetchone()
        if row is None:
            return None
        return StoredRecord(*row[:-1], document_ids=tuple(row[-1]))

    def recent_queries(self, user_login: str | None, limit: int) -> list[StoredRecord]:
        with connect(self._db) as conn:
            rows = conn.execute(
                f"SELECT {_COLUMNS}, answer->>'answer_summary' FROM app.qa_history"  # noqa: S608
                " WHERE %(login)s::text IS NULL OR user_login = %(login)s ORDER BY id DESC LIMIT %(limit)s",
                {"login": user_login, "limit": limit},
            ).fetchall()
        return [StoredRecord(*row[:-1], answer_summary=row[-1]) for row in rows]

    def ping(self) -> None:
        with connect(self._db) as conn:
            conn.execute("SELECT 1 FROM app.qa_history LIMIT 0")
