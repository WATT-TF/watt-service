"""보관함 API(화면 API 명세 v2.1 D1·D2·D3·D5·D6). 문서는 app.documents 에 남기고, 지우기는 삭제 표시만 한다.

D3 스크랩은 질문 결과(queries)와 알림(alarm)만 만든다. SMP·현황(smp·efos)은 그 화면 API(1차 목업)가 생기면 붙인다(501).
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from . import basis, ref_context
from . import doc_builders as build
from .api_common import (
    AnswerScope,
    ErrorBody,
    get_catalog,
    get_clock,
    get_current_user,
    get_documents,
    get_store,
    http_error,
    require_store,
)
from .catalog import AlertNotFound, DataCatalog, LoadNotAvailable
from .documents import DeleteForbidden, DocumentFilter, DocumentStore, NewDocument, StoredDocument
from .history import HistoryStore, scopes_of
from .users import User

log = logging.getLogger("watt_be")
router = APIRouter(prefix="/api/documents", tags=["documents"])
MAX_SCRAP_QUERIES = 20
MAX_DELETE = 100


class Author(BaseModel):
    name: str
    team: str | None


class DocumentItem(BaseModel):
    id: str = Field(description="doc_<숫자>")
    category: str = Field(description="question | efos | alarm | smp | report")
    format: str = Field(description="scrap | report")
    report_kind: str | None
    title: str
    author: Author
    is_auto: bool = Field(description="자동 보고서(WATT AGENT). 모두에게 보이고 지울 수 없음")
    can_delete: bool = Field(description="본인 문서이고 자동 보고서가 아님")
    created_at: str
    data_basis: dict[str, Any] | None = Field(description="만든 때의 자료 기준(상세와 같음). 기록이 없으면 null")
    answer_scope: AnswerScope | None = Field(
        description="문서가 다룬 설비·기간(상세와 같은 값, 모든 종류). 모르는 칸은 facility_ids·period 가 null"
    )


class DocumentList(BaseModel):
    items: list[DocumentItem]
    page: int
    size: int
    total: int
    total_all: int = Field(description="같은 범위에서 조건 없이 센 수. 0이면 처음부터 빔")


class DocumentDetail(DocumentItem):
    data_basis: dict[str, Any] | None = Field(description="만든 때의 자료 기준")
    data_scope: dict[str, Any] | None
    source: dict[str, Any] | None
    references: list[dict[str, Any]] = Field(description="참고자료. status: ok | deleted")
    footer: dict[str, Any] | None = Field(description="보고서 번호·검증 서명·모델·프롬프트 버전·query_ids")
    body: dict[str, Any] | None
    answer_scope: AnswerScope = Field(
        description="문서가 다룬 설비·기간. 질문 스크랩은 원래 질의의 조건(없으면 답의 figures), 알림은 알림 설비·기간"
    )


class ScrapSource(BaseModel):
    type: Literal["queries", "alarm", "smp", "efos"]
    query_ids: list[str] | None = Field(default=None, max_length=MAX_SCRAP_QUERIES)
    alarm_id: str | None = Field(default=None, max_length=128)


class ScrapRequest(BaseModel):
    source: ScrapSource


class ScrapResult(BaseModel):
    document_ids: list[str]
    skipped: int = Field(description="답이 없어(차단·실패) 빼고 처리한 수")


class BulkDelete(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=MAX_DELETE)


class Deleted(BaseModel):
    deleted: int


def _docs(store: DocumentStore | None) -> DocumentStore:
    if store is None:
        raise http_error(503, "history_disabled", "DB 설정 없음")
    return store


def _scopes(history: HistoryStore | None, doc: StoredDocument) -> list[dict[str, Any] | None]:
    """질문 문서가 가리키는 질의마다 저장된 조건(목록·상세의 answer_scope 설비·기간). 질문 문서가 아니면 빈 목록."""
    ids = ref_context.query_ids(doc)
    return scopes_of(history, ids) if history is not None and ids else []


def _registered(user: User) -> int:
    if user.id is None:  # DB 없는 개발용 사용자
        raise http_error(403, "forbidden", "등록된 사용자만 문서를 만들거나 지울 수 있습니다")
    return user.id


def _number(value: str) -> int:
    number = build.parse_doc_id(value)
    if number is None:
        raise http_error(404, "not_found", "문서 없음")
    return number


def _query_scraps(history: HistoryStore, query_ids: list[str], user: User, data_basis) -> tuple[list[NewDocument], int]:  # noqa: ANN001
    rows = [history.find_query(q) for q in dict.fromkeys(query_ids)]
    if any(r is None for r in rows):
        raise http_error(404, "not_found", "없는 질의가 있습니다")
    built = [build.question_scrap(r, user, data_basis) for r in rows if r is not None]
    docs = [d for d in built if d is not None]
    return docs, len(built) - len(docs)


def _alarm_scrap(catalog: DataCatalog | None, alarm_id: str, user: User, data_basis) -> NewDocument:  # noqa: ANN001
    if catalog is None:
        raise http_error(503, "data_disabled", "DB 설정 없음")
    try:
        load_id, detail = catalog.alert_detail(alarm_id)
    except AlertNotFound as exc:
        raise http_error(404, "not_found", "알림 없음") from exc
    except LoadNotAvailable as exc:
        raise http_error(503, "load_unavailable", str(exc)) from exc
    return build.alarm_scrap(detail, load_id, user, data_basis)


@router.get("", response_model=DocumentList, responses={401: {"model": ErrorBody}, 503: {"model": ErrorBody}},
            summary="보관함 목록([내 문서]·[팀 문서]·전체(all), 자동 보고서는 늘 포함)")  # fmt: skip
def list_documents(
    store: Annotated[DocumentStore | None, Depends(get_documents)],
    history: Annotated[HistoryStore | None, Depends(get_store)],
    user: Annotated[User, Depends(get_current_user)],
    scope: Literal["mine", "team", "all"] = "mine",
    category: Annotated[list[Literal["question", "efos", "alarm", "smp", "report"]] | None, Query()] = None,
    format: Annotated[list[Literal["scrap", "report"]] | None, Query()] = None,  # noqa: A002 — 명세의 쿼리 이름
    report_kind: Annotated[list[Literal["weekly", "monthly"]] | None, Query()] = None,
    start: date | None = None,
    end: date | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 10,
) -> dict[str, Any]:
    flt = DocumentFilter(user.id, user.team, scope, tuple(category or ()), tuple(format or ()),
                         tuple(report_kind or ()), start, end, q.strip() if q and q.strip() else None, page, size)  # fmt: skip
    result = _docs(store).list(flt)
    return {"items": [build.list_item(d, user, _scopes(history, d)) for d in result.items], "page": page, "size": size,
            "total": result.total, "total_all": result.total_all}  # fmt: skip


@router.get("/{document_id}", response_model=DocumentDetail,
            responses={code: {"model": ErrorBody} for code in (401, 404, 503)}, summary="문서 1건(본문 포함)")  # fmt: skip
def get_document(
    document_id: str,
    store: Annotated[DocumentStore | None, Depends(get_documents)],
    history: Annotated[HistoryStore | None, Depends(get_store)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    docs = _docs(store)
    doc = docs.get(_number(document_id))
    if doc is None:
        raise http_error(404, "not_found", "문서 없음")
    return build.detail(doc, user, docs.titles(build.ref_doc_numbers(doc.ref_docs)), _scopes(history, doc))


@router.post("/scraps", status_code=201, response_model=ScrapResult,
             responses={code: {"model": ErrorBody} for code in (401, 403, 404, 422, 501, 503)},
             summary="스크랩 만들기(질문 결과는 카드마다 1건, 답 없는 카드는 건너뜀)")  # fmt: skip
def create_scraps(
    body: ScrapRequest,
    store: Annotated[DocumentStore | None, Depends(get_documents)],
    history: Annotated[HistoryStore | None, Depends(get_store)],
    catalog: Annotated[DataCatalog | None, Depends(get_catalog)],
    clock: Annotated[basis.Clock, Depends(get_clock)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    docs, source = _docs(store), body.source
    _registered(user)
    data_basis = basis.current_basis(catalog, clock)
    if source.type == "queries":
        if not source.query_ids:
            raise http_error(422, "bad_request", "query_ids 가 필요합니다")
        new, skipped = _query_scraps(require_store(history), source.query_ids, user, data_basis)
    elif source.type == "alarm":
        if not source.alarm_id:
            raise http_error(422, "bad_request", "alarm_id 가 필요합니다")
        new, skipped = [_alarm_scrap(catalog, source.alarm_id, user, data_basis)], 0
    else:
        raise http_error(501, "not_implemented", f"{source.type} 스크랩은 그 화면 API 뒤에 붙입니다")
    return {"document_ids": [build.doc_id(docs.add(d)) for d in new], "skipped": skipped}


def _delete(store: DocumentStore, numbers: list[int], user: User) -> int:
    try:
        return store.delete(numbers, _registered(user))
    except DeleteForbidden as exc:
        raise http_error(403, "forbidden", "남의 문서나 자동 보고서는 지울 수 없습니다") from exc


@router.delete("/{document_id}", status_code=204,
               responses={code: {"model": ErrorBody} for code in (401, 403, 404, 503)},
               summary="문서 삭제(삭제 표시). 본인 문서만, 자동 보고서 불가")  # fmt: skip
def delete_document(
    document_id: str,
    store: Annotated[DocumentStore | None, Depends(get_documents)],
    user: Annotated[User, Depends(get_current_user)],
) -> Response:
    if _delete(_docs(store), [_number(document_id)], user) == 0:
        raise http_error(404, "not_found", "문서 없음(이미 지웠거나 없는 문서)")
    return Response(status_code=204)


@router.post("/bulk-delete", response_model=Deleted,
             responses={code: {"model": ErrorBody} for code in (401, 403, 422, 503)},
             summary="여러 문서 삭제. 하나라도 지울 수 없으면 아무것도 지우지 않고 403")  # fmt: skip
def bulk_delete(
    body: BulkDelete,
    store: Annotated[DocumentStore | None, Depends(get_documents)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    numbers = [build.parse_doc_id(i) for i in body.ids]
    if any(n is None for n in numbers):
        raise http_error(422, "bad_request", "문서 ID 는 doc_<숫자> 입니다")
    return {"deleted": _delete(_docs(store), [n for n in numbers if n is not None], user)}
