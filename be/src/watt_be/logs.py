"""검증로그(LOGS) 조회: app.qa_history 를 결과별로 묶어 읽는다. 라우터는 routes_logs.py.

결과(result) 판정은 한 규칙이다(result_of, SQL 은 _RESULT_SQL — 둘을 같이 고친다):
  오류가 있으면 STATE_BY_ERROR 에서 blocked 인 코드는 blocked, 나머지는 failed
  답이 refused 면 refused, 아니면 meta.retry_count > 0 이면 retry_pass, 아니면 pass
기간은 질의 일시(KST 날짜)다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Protocol

from .db import connect
from .queries import STATE_BY_ERROR
from .settings import DBSettings

RESULTS = ("pass", "retry_pass", "blocked", "refused", "failed")
BLOCKED_CODES = sorted(code for code, state in STATE_BY_ERROR.items() if state == "blocked")


def retry_count(answer: dict[str, Any] | None) -> int:
    value = ((answer or {}).get("meta") or {}).get("retry_count")
    return int(value) if isinstance(value, int | float) and not isinstance(value, bool) else 0


def result_of(error_code: str | None, answer: dict[str, Any] | None) -> str:
    if error_code is not None:
        return "blocked" if error_code in BLOCKED_CODES else "failed"
    if (answer or {}).get("status") == "refused":
        return "refused"
    return "retry_pass" if retry_count(answer) > 0 else "pass"


_RETRY_SQL = (
    "(CASE WHEN jsonb_typeof(answer->'meta'->'retry_count') = 'number'"
    " THEN (answer->'meta'->>'retry_count')::numeric ELSE 0 END)"
)
_RESULT_SQL = f"""(CASE
  WHEN error_code IS NOT NULL THEN (CASE WHEN error_code = ANY(%(blocked)s) THEN 'blocked' ELSE 'failed' END)
  WHEN answer->>'status' = 'refused' THEN 'refused'
  WHEN {_RETRY_SQL} > 0 THEN 'retry_pass'
  ELSE 'pass' END)"""
_DAY = "(created_at AT TIME ZONE 'Asia/Seoul')::date"
_DOC_COUNT = (
    "(SELECT count(*) FROM app.documents d WHERE d.source @> jsonb_build_object('query_ids',"
    " jsonb_build_array(h.query_id)) AND d.deleted_at IS NULL)"
)


@dataclass(frozen=True)
class LogFilter:
    results: tuple[str, ...] = ()
    model: str | None = None
    q: str | None = None
    start: date | None = None
    end: date | None = None
    page: int = 1
    size: int = 10


@dataclass(frozen=True)
class ResultCount:
    result: str
    count: int
    retry_sum: float  # retry_pass 평균 재시도 수 계산용
    elapsed_avg_ms: float | None
    elapsed_max_ms: int | None


@dataclass(frozen=True)
class LogItem:
    query_id: str
    created_at: datetime
    question: str
    user_name: str
    user_team: str | None
    model: str | None
    result: str
    elapsed_ms: int
    documents_count: int
    answer_status: str | None = None  # 답 JSON 의 status(answered·partial·refused). 답이 없으면(오류·차단) None
    answer_summary: str | None = None  # 답 JSON 의 answer_summary 그대로


@dataclass(frozen=True)
class LogPage:
    items: list[LogItem]
    total: int
    total_all: int
    models: list[str]


@dataclass(frozen=True)
class LogRecord:
    query_id: str
    created_at: datetime
    question: str
    user_login: str
    user_name: str
    user_team: str | None
    auth_method: str
    error_code: str | None
    error_message: str | None
    answer: dict[str, Any] | None
    model: str | None
    prompt_version: str | None
    ext_llm_model: str | None
    tool_calls: list[dict[str, Any]] | None
    validation: dict[str, Any] | None
    elapsed_ms: int
    scope: dict[str, Any] | None
    ref_docs: list[dict[str, Any]] | None
    run_log: dict[str, Any] | None
    documents: list[dict[str, Any]]


class LogStore(Protocol):
    def counts(self, start: date | None, end: date | None) -> list[ResultCount]:
        """기간 안 질의를 결과별로 센다."""
        ...

    def list(self, flt: LogFilter) -> LogPage: ...

    def detail(self, query_id: str) -> LogRecord | None: ...


def _period(start: date | None, end: date | None, params: dict[str, Any]) -> list[str]:
    parts = []
    if start:
        parts.append(f"{_DAY} >= %(start)s")
        params["start"] = start
    if end:
        parts.append(f"{_DAY} <= %(end)s")
        params["end"] = end
    return parts


def _where(parts: list[str]) -> str:
    return f" WHERE {' AND '.join(parts)}" if parts else ""


class PgLogStore:
    """watt_app 계정으로 qa_history·documents 를 읽기만 한다."""

    def __init__(self, db: DBSettings) -> None:
        self._db = db

    def counts(self, start: date | None, end: date | None) -> list[ResultCount]:
        params: dict[str, Any] = {"blocked": BLOCKED_CODES}
        where = _where(_period(start, end, params))
        sql = (
            f"SELECT result, count(*), coalesce(sum(retry), 0), avg(elapsed_ms), max(elapsed_ms) FROM"  # noqa: S608
            f" (SELECT {_RESULT_SQL} AS result, {_RETRY_SQL} AS retry, elapsed_ms FROM app.qa_history{where}) r"
            " GROUP BY result"
        )
        with connect(self._db) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            ResultCount(r[0], int(r[1]), float(r[2]), float(r[3]) if r[3] is not None else None, r[4]) for r in rows
        ]

    def list(self, flt: LogFilter) -> LogPage:
        params: dict[str, Any] = {"blocked": BLOCKED_CODES, "limit": flt.size, "offset": (flt.page - 1) * flt.size}
        parts = _period(flt.start, flt.end, params)
        if flt.results:
            parts.append(f"{_RESULT_SQL} = ANY(%(results)s)")
            params["results"] = list(flt.results)
        if flt.model:
            parts.append("model = %(model)s")
            params["model"] = flt.model
        if flt.q:
            parts.append("question ILIKE %(q)s ESCAPE '\\'")
            params["q"] = "%" + flt.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where = _where(parts)
        columns = (
            f"query_id, created_at, question, user_name, user_team, model, {_RESULT_SQL}, elapsed_ms, {_DOC_COUNT},"
            " answer->>'status', answer->>'answer_summary'"
        )
        with connect(self._db) as conn:
            rows = conn.execute(
                f"SELECT {columns} FROM app.qa_history h{where}"  # noqa: S608
                " ORDER BY created_at DESC, id DESC LIMIT %(limit)s OFFSET %(offset)s",
                params,
            ).fetchall()
            total = conn.execute(f"SELECT count(*) FROM app.qa_history h{where}", params).fetchone()[0]  # noqa: S608
            total_all = conn.execute("SELECT count(*) FROM app.qa_history").fetchone()[0]
            models = conn.execute(
                "SELECT DISTINCT model FROM app.qa_history WHERE model IS NOT NULL ORDER BY model"
            ).fetchall()
        return LogPage([LogItem(*r) for r in rows], int(total), int(total_all), [m[0] for m in models])

    def detail(self, query_id: str) -> LogRecord | None:
        docs = (
            "coalesce((SELECT jsonb_agg(jsonb_build_object('id', 'doc_' || d.id, 'category', d.category,"
            " 'format', d.format, 'title', d.title) ORDER BY d.id) FROM app.documents d"
            " WHERE d.source @> jsonb_build_object('query_ids', jsonb_build_array(h.query_id))"
            " AND d.deleted_at IS NULL), '[]'::jsonb)"
        )
        with connect(self._db) as conn:
            row = conn.execute(
                "SELECT query_id, created_at, question, user_login, user_name, user_team, auth_method, error_code,"
                " error_message, answer, model, prompt_version, ext_llm_model, tool_calls, validation, elapsed_ms,"
                f" scope, ref_docs, run_log, {docs} FROM app.qa_history h"  # noqa: S608
                " WHERE query_id = %s ORDER BY id DESC LIMIT 1",
                (query_id,),
            ).fetchone()
        return LogRecord(*row) if row else None
