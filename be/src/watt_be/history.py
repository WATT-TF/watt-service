"""질의 이력 저장소(DB app.qa_history). 표 정의는 infra/db/app_schema.sql.

라우터는 HistoryStore 인터페이스만 본다. 테스트는 가짜 저장소로 바꿔 끼운다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from .settings import DBSettings


@dataclass(frozen=True)
class QaRecord:
    """/api/ask 한 번. answer와 error_code 중 하나만 채운다."""

    query_id: str
    question: str
    answer_schema: str
    elapsed_ms: int
    ext_llm_model: str
    answer: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
    tool_calls: list[dict[str, Any]] | None = None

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
    answer: dict[str, Any] | None = field(default=None)


class HistoryStore(Protocol):
    def save(self, record: QaRecord) -> int:
        """저장하고 이력 id를 돌려준다."""
        ...

    def recent(self, limit: int) -> list[StoredRecord]: ...

    def get(self, history_id: int) -> StoredRecord | None: ...

    def ping(self) -> None:
        """연결 확인. 실패하면 예외."""
        ...


_COLUMNS = "id, created_at, query_id, question, status, error_code, model, ext_llm_model, elapsed_ms"


class PgHistoryStore:
    """psycopg로 watt_app 계정에 접속한다. 요청마다 연결을 연다(시연 규모)."""

    def __init__(self, db: DBSettings) -> None:
        self._conninfo = {
            "host": db.host,
            "port": db.port,
            "dbname": db.name,
            "user": db.user,
            "password": db.password,
            "connect_timeout": 3,
            "application_name": "watt-api",
        }

    def _connect(self):  # noqa: ANN202
        import psycopg

        return psycopg.connect(**self._conninfo)

    def save(self, record: QaRecord) -> int:
        from psycopg.types.json import Jsonb

        meta = record.meta
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO app.qa_history (query_id, question, status, error_code, error_message, answer,
                  answer_schema, model, prompt_version, ext_llm_model, tool_calls, validation, elapsed_ms)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    record.query_id,
                    record.question,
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
                ),
            ).fetchone()
        return int(row[0])

    def recent(self, limit: int) -> list[StoredRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM app.qa_history ORDER BY id DESC LIMIT %s",  # noqa: S608
                (limit,),
            ).fetchall()
        return [StoredRecord(*row) for row in rows]

    def get(self, history_id: int) -> StoredRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {_COLUMNS}, answer FROM app.qa_history WHERE id = %s",  # noqa: S608
                (history_id,),
            ).fetchone()
        return StoredRecord(*row) if row else None

    def ping(self) -> None:
        with self._connect() as conn:
            conn.execute("SELECT 1 FROM app.qa_history LIMIT 0")
