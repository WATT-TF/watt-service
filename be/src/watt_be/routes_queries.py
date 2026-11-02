"""질문하기 API(화면 API 명세 v2.1 Q1·Q2·Q3). 질의는 성공·실패 모두 app.qa_history 에 남기고, 저장한 행으로 답한다."""

from __future__ import annotations

import logging
import time
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from watt_contracts import SCHEMA_VERSION

from . import queries, ref_context
from .api_common import (
    AnswerScope,
    ErrorBody,
    get_agent,
    get_catalog,
    get_current_user,
    get_documents,
    get_settings,
    get_store,
    http_error,
    require_store,
)
from .catalog import AlertNotFound, DataCatalog
from .doc_builders import parse_doc_id, ref_doc_numbers
from .documents import DocumentStore
from .history import HistoryStore, QaRecord, StoredRecord, scopes_of
from .ports import AgentFailure, AgentPort, run_log_of
from .queries import QueryInputError, QueryRequest, QueryScope
from .ref_context import RefContext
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
    answer_scope: AnswerScope | None = Field(
        description="답이 다룬 설비·기간(설비는 조건, 없으면 figures). state=done 일 때만"
    )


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


def _contexts(
    body: QueryRequest, catalog: DataCatalog | None, docs: DocumentStore | None, store: HistoryStore
) -> dict[int, RefContext]:
    """선택 문서마다 원본에서 설비·기간을 꺼낸다. 원본이 없거나 읽기에 실패하면 그 문서는 ID 만 넘긴다.
    질문 문서의 설비는 원래 질의의 조건(qa_history.scope)에서 읽는다."""
    out: dict[int, RefContext] = {}
    for n, ref in enumerate(body.references or []):
        try:
            if ref.type == "alarm" and catalog is not None and ref.id:
                out[n] = ref_context.from_alert(catalog.alert_detail(ref.id)[1], body.question)
            elif ref.type in ("report", "scrap") and docs is not None:
                number = parse_doc_id(ref.id or "")
                doc = docs.get(number) if number is not None else None
                if doc is not None:
                    out[n] = ref_context.from_document(doc, scopes_of(store, ref_context.query_ids(doc)), body.question)
        except AlertNotFound:
            continue
        except Exception:
            log.warning("선택 문서 조건 읽기 실패 type=%s id=%s", ref.type, ref.id, exc_info=True)
    return out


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
    catalog: Annotated[DataCatalog | None, Depends(get_catalog)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    try:
        queries.validate(body)
    except QueryInputError as exc:
        raise http_error(exc.status, exc.code, exc.message) from exc
    store = require_store(store)
    contexts = _contexts(body, catalog, docs, store)
    try:
        queries.check_contexts(contexts)
    except QueryInputError as exc:
        raise http_error(exc.status, exc.code, exc.message) from exc
    query_id = str(uuid.uuid4())
    question = queries.agent_question(body, contexts)
    base = {
        "query_id": query_id,
        "question": body.question,
        "user": user,
        "auth_method": settings.auth.mode,
        "answer_schema": SCHEMA_VERSION,
        "ext_llm_model": settings.ext_llm.model,
        "scope": queries.scope_json(body),
        "ref_docs": queries.refs_json(body),
        "run_log": {"agent_question": question},  # ai 에 넘긴 문장 그대로(조건·참고 줄 포함). L3 env 에 보인다
    }
    started = time.perf_counter()
    try:
        answer = queries.user_answer(agent.ask(query_id, question), body.question)
        outcome: dict[str, Any] = {"answer": answer}
    except AgentFailure as exc:
        outcome = {"error_code": exc.code, "error_message": exc.message}
    elapsed = int((time.perf_counter() - started) * 1000)
    base["run_log"] |= run_log_of(agent) or {}  # 확장 계획기의 시도별 기록(계획기·시도·시간·대체 이유). L3 에 보인다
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
