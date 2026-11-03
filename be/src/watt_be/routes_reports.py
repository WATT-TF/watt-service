"""운영보고서 API(BE 전달 자료 2-1절). 생성·출력은 reports.ReportService, 저장된 보고서 조회는 보관함 API(routes_documents)가 한다.

출력은 저장된 본문으로 그린다(HTML 은 화면에서 열고, PDF 는 내려받기). FE 는 PDF 실패를 브라우저 인쇄로 숨기지 않는다(2-3절).
화면 미리 보기(preview, html 만)는 출력이 아니어서 출력 완료 기록을 남기지 않는다.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from . import basis
from . import doc_builders as build
from .api_common import (
    ErrorBody,
    get_catalog,
    get_clock,
    get_current_user,
    get_documents,
    get_report_service,
    get_report_store,
    http_error,
)
from .catalog import DataCatalog, LoadNotAvailable
from .documents import DocumentStore, StoredDocument
from .report_alerts import ReplayGenerationChanged
from .report_store import ReportStore
from .reports import ReportFailure, ReportRequest, ReportService
from .users import User

router = APIRouter(prefix="/api/documents", tags=["reports"])
MAX_FACILITIES = 50


class CreateReport(BaseModel):
    report_kind: Literal["weekly", "monthly"]
    period_start: date = Field(description="주간은 월요일, 월간은 1일")
    facility_ids: list[str] | None = Field(default=None, max_length=MAX_FACILITIES,
                                           description="생략 = 종료일까지 기록이 확인된 설비 전부")  # fmt: skip
    sections: list[str] = Field(default=["daily", "facility"], max_length=2,
                                description="끌 수 있는 절(daily·facility)에서 넣을 것")  # fmt: skip


class ReportCreatedBody(BaseModel):
    document_id: str = Field(description="doc_<숫자>")
    attempt_id: str = Field(description="실행 기록 묶음 ID(uuid)")


class CheckFailure(BaseModel):
    stage: str = Field(description="input_check | row_check_04 | aggregate_check")
    error_code: str


class ReportErrorBody(ErrorBody):
    check: CheckFailure | None = Field(default=None, description="report_check_failed 일 때만")


class ReportEventItem(BaseModel):
    attempt_id: str
    event: str = Field(description="started | validated | saved | skipped_duplicate | exported | failed")
    trigger: str = Field(description="manual | backfill | export")
    report_kind: str | None
    period_start: str | None
    stage: str | None = Field(description="failed 일 때 단계")
    error_code: str | None
    message: str | None
    detail: dict[str, Any] | None
    occurred_at: str


class ReportEvents(BaseModel):
    items: list[ReportEventItem]


def _failure(exc: ReportFailure) -> HTTPException:
    detail: dict[str, Any] = {"error_code": exc.code, "message": exc.message}
    if exc.check is not None:
        detail["check"] = exc.check
    return HTTPException(status_code=exc.status, detail=detail)


@router.post("/reports", status_code=201, response_model=ReportCreatedBody,
             responses={code: {"model": ReportErrorBody} for code in (401, 403, 409, 422, 500, 501, 503)},
             summary="운영보고서 수동 생성(주간). 같은 기간을 다시 만들면 새 문서")  # fmt: skip
def create_report(
    body: CreateReport,
    service: Annotated[ReportService | None, Depends(get_report_service)],
    catalog: Annotated[DataCatalog | None, Depends(get_catalog)],
    clock: Annotated[basis.Clock, Depends(get_clock)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    if service is None:
        raise http_error(503, "history_disabled", "DB 설정 없음")
    if user.id is None:
        raise http_error(403, "forbidden", "등록된 사용자만 보고서를 만들 수 있습니다")
    req = ReportRequest(body.report_kind, body.period_start,
                        tuple(body.facility_ids) if body.facility_ids is not None else None, tuple(body.sections))  # fmt: skip
    try:
        created = service.create(req, user, basis.current_basis(catalog, clock), clock)
    except LoadNotAvailable as exc:
        raise http_error(503, "load_unavailable", str(exc)) from exc
    except ReplayGenerationChanged as exc:
        raise http_error(
            409, "replay_generation_changed", f"리플레이 세대가 바뀌었습니다. 다시 요청하세요({exc})"
        ) from exc
    except ReportFailure as exc:
        raise _failure(exc) from exc
    return {"document_id": build.doc_id(created.document_id), "attempt_id": str(created.attempt_id)}


def _document(docs: DocumentStore | None, document_id: str) -> StoredDocument:
    if docs is None:
        raise http_error(503, "history_disabled", "DB 설정 없음")
    number = build.parse_doc_id(document_id)
    doc = docs.get(number) if number is not None else None
    if doc is None:
        raise http_error(404, "not_found", "문서 없음")
    return doc


def _report(docs: DocumentStore | None, document_id: str) -> StoredDocument:
    doc = _document(docs, document_id)
    if doc.format != "report":
        raise http_error(404, "not_found", "보고서 없음")
    return doc


@router.get("/{document_id}/export", response_class=Response,
            responses={200: {"content": {"text/html": {}, "application/pdf": {}, "application/hwp+zip": {}},
                             "description": "HTML·PDF·한글(HWPX, 월간만)"},
                       **{code: {"model": ErrorBody} for code in (401, 404, 422, 500, 501, 503)}},
            summary="보고서 출력(저장된 본문 + 템플릿). html 은 화면에서 열고 pdf·hwpx 는 내려받는다. hwpx 는 월간만(주간 501)")  # fmt: skip
def export_report(
    document_id: str,
    docs: Annotated[DocumentStore | None, Depends(get_documents)],
    service: Annotated[ReportService | None, Depends(get_report_service)],
    user: Annotated[User, Depends(get_current_user)],
    fmt: Annotated[Literal["html", "pdf", "hwpx"], Query(alias="format")] = "pdf",
    preview: Annotated[bool, Query(description="화면 미리 보기(html 만). 출력 완료 기록을 남기지 않는다")] = False,
) -> Response:
    if preview and fmt != "html":
        raise http_error(422, "bad_request", "미리 보기는 format=html 만 됩니다")
    doc = _document(docs, document_id)
    if doc.format != "report":
        raise http_error(501, "not_implemented", "스크랩은 출력을 지원하지 않습니다(보고서만)")
    if service is None:
        raise http_error(503, "history_disabled", "DB 설정 없음")
    try:
        file = service.export(doc, fmt, user, preview=preview)
    except ReportFailure as exc:
        raise _failure(exc) from exc
    disposition = "inline" if fmt == "html" else "attachment"
    headers = {
        "Content-Disposition": f"{disposition}; filename=\"report.{fmt}\"; filename*=UTF-8''{quote(file.filename)}"
    }
    return Response(file.content, media_type=file.media_type, headers=headers)


@router.get("/{document_id}/events", response_model=ReportEvents,
            responses={code: {"model": ErrorBody} for code in (401, 404, 503)},
            summary="보고서 실행 기록(생성 시도·출력). 화면 계산·검증 근거 탭")  # fmt: skip
def report_events(
    document_id: str,
    docs: Annotated[DocumentStore | None, Depends(get_documents)],
    store: Annotated[ReportStore | None, Depends(get_report_store)],
    _user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    if store is None:
        raise http_error(503, "history_disabled", "DB 설정 없음")
    doc = _report(docs, document_id)
    items = [
        {"attempt_id": str(e.attempt_id), "event": e.event, "trigger": e.trigger, "report_kind": e.report_kind,
         "period_start": e.period_start.isoformat() if e.period_start else None, "stage": e.stage,
         "error_code": e.error_code, "message": e.message, "detail": e.detail,
         "occurred_at": e.occurred_at.isoformat()}
        for e in store.events(doc.id)
    ]  # fmt: skip
    return {"items": items}
