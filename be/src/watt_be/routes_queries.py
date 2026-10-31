"""질문하기 API(화면 API 명세 v2.1 Q1·Q2·Q3). 질의는 성공·실패 모두 app.qa_history 에 남기고, 저장한 행으로 답한다."""

from __future__ import annotations

import logging
import time
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from watt_contracts import SCHEMA_VERSION

from . import queries
from .api_common import (
    ErrorBody,
    get_agent,
    get_current_user,
    get_documents,
    get_settings,
    get_store,
    http_error,
    require_store,
)
from .doc_builders import ref_doc_numbers
from .documents import DocumentStore
from .history import HistoryStore, QaRecord, StoredRecord
from .ports import AgentFailure, AgentPort
from .queries import QueryInputError, QueryRequest, QueryScope
from .settings import Settings
from .users import User

log = logging.getLogger("watt_be")
router = APIRouter(prefix="/api/queries", tags=["queries"])


class QueryRef(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: str
    id: str | None = None
    title: str | None = Field(default=None, description="보고서·스크랩의 원본 제목(알림 등은 null)")
    status: str | None = Field(default=None, description="ok | deleted(원본이 지워짐). 보고서·스크랩만")


class Blocked(BaseModel):
    retry_count: int | None
    reason: str
    rule_errors: list[Any]


class QueryError(BaseModel):
    error_code: str
    message: str


class DataScope(BaseModel):
    source: str = Field(description="db | replay | files(질문 답은 제공 CSV 전체)")
    cap_applied: bool
    data_until: str
    load_id: str | None
    replay_generation: int | None


class QueryResult(BaseModel):
    query_id: str
    history_id: int
    state: Literal["done", "blocked", "failed"]
    elapsed_ms: int
    question: str
    scope: QueryScope | None
    references: list[QueryRef]
    answer: dict[str, Any] | None = Field(description="06 답 원본(state=done)")
    blocked: Blocked | None
    error: QueryError | None
    document_ids: list[str] = Field(description="이 질의로 만든 스크랩·보고서")
    data_scope: DataScope


class RecentQuery(BaseModel):
    query_id: str
    question: str
    answer_summary: str | None
    state: Literal["done", "blocked", "failed"]
    status: str | None = Field(description="06 status(answered·partial·refused). 답이 없으면 null")
    created_at: str


class RecentQueries(BaseModel):
    items: list[RecentQuery]


def _result(row: StoredRecord, docs: DocumentStore | None) -> dict[str, Any]:
    numbers = ref_doc_numbers(row.ref_docs)
    return queries.result(row, docs.titles(numbers) if docs is not None and numbers else None)


def _save(store: HistoryStore, record: QaRecord) -> None:
    try:
        store.save(record)
    except Exception as exc:
        log.exception("이력 저장 실패 query_id=%s", record.query_id)
        raise http_error(503, "history_unavailable", "이력 저장 실패") from exc


@router.post(
    "",
    response_model=QueryResult,
    responses={code: {"model": ErrorBody} for code in (401, 422, 503)},
    summary="질문 1건(동기). 답·차단·실패 모두 200 과 state 로 돌려주고 이력에 남긴다",
)
def ask_query(
    body: QueryRequest,
    agent: Annotated[AgentPort, Depends(get_agent)],
    settings: Annotated[Settings, Depends(get_settings)],
    store: Annotated[HistoryStore | None, Depends(get_store)],
    docs: Annotated[DocumentStore | None, Depends(get_documents)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    try:
        queries.validate(body)
    except QueryInputError as exc:
        raise http_error(exc.status, exc.code, exc.message) from exc
    store = require_store(store)
    query_id = str(uuid.uuid4())
    base = {
        "query_id": query_id,
        "question": body.question,
        "user": user,
        "auth_method": settings.auth.mode,
        "answer_schema": SCHEMA_VERSION,
        "ext_llm_model": settings.ext_llm.model,
        "scope": queries.scope_json(body),
        "ref_docs": queries.refs_json(body),
    }
    started = time.perf_counter()
    try:
        answer = agent.ask(query_id, queries.agent_question(body))
        outcome: dict[str, Any] = {"answer": answer}
    except AgentFailure as exc:
        outcome = {"error_code": exc.code, "error_message": exc.message}
    elapsed = int((time.perf_counter() - started) * 1000)
    _save(store, QaRecord(**base, elapsed_ms=elapsed, **outcome))
    row = store.find_query(query_id)
    if row is None:  # 방금 넣은 행이 안 보이면 저장소 문제다
        raise http_error(503, "history_unavailable", "저장한 이력을 다시 읽지 못함")
    return _result(row, docs)


@router.get(
    "",
    response_model=RecentQueries,
    responses={401: {"model": ErrorBody}, 503: {"model": ErrorBody}},
    summary="최근 조회 내용(기본: 내 질문만)",
)
def recent_queries(
    store: Annotated[HistoryStore | None, Depends(get_store)],
    user: Annotated[User, Depends(get_current_user)],
    mine: bool = True,
    limit: Annotated[int, Query(ge=1, le=50)] = 4,
) -> dict[str, Any]:
    rows = require_store(store).recent_queries(user.login_id if mine else None, limit)
    return {"items": [queries.recent_item(row) for row in rows]}


@router.get(
    "/{query_id}",
    response_model=QueryResult,
    responses={code: {"model": ErrorBody} for code in (401, 404, 503)},
    summary="저장된 질의 결과 다시 읽기(새로고침·LOGS에서 이동)",
)
def get_query(
    query_id: str,
    store: Annotated[HistoryStore | None, Depends(get_store)],
    docs: Annotated[DocumentStore | None, Depends(get_documents)],
    _user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    row = require_store(store).find_query(query_id)
    if row is None:
        raise http_error(404, "not_found", "질의 기록 없음")
    return _result(row, docs)
