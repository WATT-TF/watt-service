"""검증로그 API(화면 API 명세 v2.1 L1·L2·L3). app.qa_history 를 읽기만 한다. 경로(채점·확장) 필터는 1차에서 뺐다."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from . import log_views
from .api_common import ErrorBody, get_current_user, get_documents, get_logs, http_error
from .doc_builders import ref_doc_numbers
from .documents import DocumentStore
from .logs import LogFilter, LogStore
from .users import User

router = APIRouter(prefix="/api/logs", tags=["logs"])
Result = Literal["pass", "retry_pass", "blocked", "refused", "failed"]
_ERRORS = {code: {"model": ErrorBody} for code in (401, 503)}


class Rate(BaseModel):
    count: int
    pct: float | None


class RetryPass(BaseModel):
    count: int
    avg_retry: float | None


class Latency(BaseModel):
    avg: float | None
    max: float | None


class LogSummary(BaseModel):
    total: int
    pass_rate_pct: float | None = Field(description="(pass + retry_pass) / total. 0건이면 null")
    first_pass: Rate
    retry_pass: RetryPass
    blocked: int
    refused: int
    failed: int
    latency_s: Latency


class LogUser(BaseModel):
    name: str
    team: str | None


class LogListItem(BaseModel):
    query_id: str
    at: str
    question: str
    user: LogUser
    model: str | None = Field(description="답의 meta.model(규칙 기반이면 none)")
    result: Result
    latency_s: float
    documents_count: int
    status: Literal["answered", "partial", "refused"] | None = Field(
        description="답 상태(답 JSON 의 status). 오류·차단처럼 답이 없으면 null"
    )
    answer_summary: str | None = Field(description="답 JSON 의 answer_summary 그대로. 답이 없으면 null")


class Facets(BaseModel):
    models: list[str]


class LogList(BaseModel):
    items: list[LogListItem]
    facets: Facets
    page: int
    size: int
    total: int
    total_all: int


class LogDetail(BaseModel):
    query_id: str
    question: str
    at: str
    user: dict[str, Any]
    auth_method: str
    result: Result
    scope: dict[str, Any] | None
    references: list[dict[str, Any]]
    env: dict[str, Any] = Field(
        description="model·ext_llm_model·prompt_version·latency_ms·retry_count·agent_question(ai 에 넘긴 문장)"
    )
    data_scope: dict[str, Any]
    validation: dict[str, Any] | None
    attempts: list[dict[str, Any]] | None = Field(description="ai 로그(X06) 뒤 채움. null 이면 표를 숨김")
    timing_ms: dict[str, Any] | None = Field(description="ai 로그(X06) 뒤 채움")
    tool_calls: list[dict[str, Any]] | None = Field(description="ai 로그(X06) 뒤 채움")
    answer: dict[str, Any] | None
    blocked: dict[str, Any] | None
    error: dict[str, Any] | None
    documents: list[dict[str, Any]] = Field(description="이 질의로 만든 스크랩·보고서(id·category·format·title)")


def _logs(store: LogStore | None) -> LogStore:
    if store is None:
        raise http_error(503, "history_disabled", "DB 설정 없음")
    return store


def _check_period(start: date | None, end: date | None) -> None:
    if start and end and start > end:
        raise http_error(422, "bad_request", "start 가 end 보다 뒤입니다")


@router.get("/summary", response_model=LogSummary, responses=_ERRORS, summary="LOGS 상단 지표(기간 = 질의 일시)")
def log_summary(
    store: Annotated[LogStore | None, Depends(get_logs)],
    _user: Annotated[User, Depends(get_current_user)],
    start: date | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    _check_period(start, end)
    return log_views.summary(_logs(store).counts(start, end))


@router.get("", response_model=LogList, responses=_ERRORS, summary="LOGS 목록(모든 사용자의 질의)")
def log_list(
    store: Annotated[LogStore | None, Depends(get_logs)],
    _user: Annotated[User, Depends(get_current_user)],
    result: Annotated[list[Result] | None, Query()] = None,
    model: Annotated[str | None, Query(max_length=128)] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    start: date | None = None,
    end: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 10,
) -> dict[str, Any]:
    _check_period(start, end)
    flt = LogFilter(tuple(result or ()), model or None, q.strip() if q and q.strip() else None, start, end, page, size)
    found = _logs(store).list(flt)
    return {"items": [log_views.list_item(i) for i in found.items], "facets": {"models": found.models},
            "page": page, "size": size, "total": found.total, "total_all": found.total_all}  # fmt: skip


@router.get("/{query_id}", response_model=LogDetail, responses={**_ERRORS, 404: {"model": ErrorBody}},
            summary="LOGS 상세(질문·사용자·환경·검증·답·만든 문서)")  # fmt: skip
def log_detail(
    query_id: str,
    store: Annotated[LogStore | None, Depends(get_logs)],
    docs: Annotated[DocumentStore | None, Depends(get_documents)],
    _user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    rec = _logs(store).detail(query_id)
    if rec is None:
        raise http_error(404, "not_found", "질의 기록 없음")
    numbers = ref_doc_numbers(rec.ref_docs)
    return log_views.detail(rec, docs.titles(numbers) if docs is not None and numbers else {})
