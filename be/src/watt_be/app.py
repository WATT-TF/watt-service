"""FastAPI 앱.

    uv run --package watt-be uvicorn watt_be.app:app --reload

응답 본문은 06 답변 스키마 그대로다(검증은 ai 쪽에서 끝난 상태로 온다).
질의는 모두 DB app.qa_history 에 남기고, 이력 id는 응답 헤더 X-Watt-History-Id 로 준다.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from watt_contracts import SCHEMA_VERSION

from .deps import check_db, check_ext_llm
from .history import HistoryStore, PgHistoryStore, QaRecord, StoredRecord
from .ports import AgentFailure, AgentPort, InProcessAgent
from .settings import Settings, check_startup, load_settings

log = logging.getLogger("watt_be")

# 오류 코드 → HTTP 상태
_STATUS = {"not_implemented": 501, "schema_invalid": 502, "other_error": 500, "history_unavailable": 503}
HISTORY_HEADER = "X-Watt-History-Id"


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4096, description="자연어 질의")
    query_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$", description="없으면 UUID")


class ErrorBody(BaseModel):
    error_code: str
    message: str


class HistoryItem(BaseModel):
    id: int
    created_at: str
    query_id: str
    question: str
    status: str | None = Field(description="06 status. 답을 만들지 못했으면 null")
    error_code: str | None
    model: str | None = Field(description="답의 meta.model")
    ext_llm_model: str | None = Field(description="api에 설정된 확장 모델")
    elapsed_ms: int


class HistoryDetail(HistoryItem):
    answer: dict[str, Any] | None = Field(description="06 답 전체")


def _item(row: StoredRecord) -> dict[str, Any]:
    out = {k: getattr(row, k) for k in HistoryItem.model_fields}
    return out | {"created_at": row.created_at.isoformat()}


def get_agent() -> AgentPort:
    return InProcessAgent()


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_store(request: Request) -> HistoryStore | None:
    return request.app.state.store


def _save(store: HistoryStore | None, record: QaRecord) -> int | None:
    if store is None:
        return None
    try:
        return store.save(record)
    except Exception as exc:
        log.exception("이력 저장 실패 query_id=%s", record.query_id)
        raise HTTPException(
            status_code=503, detail={"error_code": "history_unavailable", "message": "이력 저장 실패"}
        ) from exc


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    check_startup(app.state.settings)  # 서버 기동 때만. 테스트·OpenAPI 내보내기는 거치지 않는다
    yield


def create_app() -> FastAPI:
    settings = load_settings()
    app = FastAPI(
        title="WATT? API",
        version="0.1.0",
        description=f"근거형 질의응답. 답변 스키마 {SCHEMA_VERSION}",
        lifespan=_lifespan,
    )
    app.state.settings = settings
    app.state.store = PgHistoryStore(settings.db) if settings.db.enabled else None
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
        expose_headers=[HISTORY_HEADER],
    )

    @app.get("/api/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok", "answer_schema": SCHEMA_VERSION}

    @app.get("/api/health/deps", tags=["system"], summary="DB·확장 LLM 연결 점검(시연 전 확인용)")
    def health_deps(
        settings: Annotated[Settings, Depends(get_settings)], store: Annotated[HistoryStore | None, Depends(get_store)]
    ) -> dict[str, Any]:
        checks = {"db": check_db(store), "ext_llm": check_ext_llm(settings.ext_llm)}
        ok = all(c["status"] == "ok" for c in checks.values())
        return {"status": "ok" if ok else "degraded", **checks}

    @app.post(
        "/api/ask",
        tags=["qa"],
        responses={code: {"model": ErrorBody} for code in (500, 501, 502, 503)},
        summary="질의 1건에 06 스키마 답을 돌려주고 이력에 남긴다",
    )
    def ask(
        body: AskRequest,
        response: Response,
        agent: Annotated[AgentPort, Depends(get_agent)],
        settings: Annotated[Settings, Depends(get_settings)],
        store: Annotated[HistoryStore | None, Depends(get_store)],
    ) -> dict[str, Any]:
        query_id = body.query_id or str(uuid.uuid4())
        started = time.perf_counter()
        base = {
            "query_id": query_id,
            "question": body.question,
            "answer_schema": SCHEMA_VERSION,
            "ext_llm_model": settings.ext_llm.model,
        }
        try:
            answer = agent.ask(query_id, body.question)
        except AgentFailure as exc:
            elapsed = int((time.perf_counter() - started) * 1000)
            _save(store, QaRecord(**base, elapsed_ms=elapsed, error_code=exc.code, error_message=exc.message))
            raise HTTPException(
                status_code=_STATUS.get(exc.code, 500), detail={"error_code": exc.code, "message": exc.message}
            ) from exc
        elapsed = int((time.perf_counter() - started) * 1000)
        history_id = _save(store, QaRecord(**base, elapsed_ms=elapsed, answer=answer))
        if history_id is not None:
            response.headers[HISTORY_HEADER] = str(history_id)
        return answer

    @app.get("/api/history", tags=["history"], response_model=list[HistoryItem], summary="최근 질의 이력")
    def history_list(
        store: Annotated[HistoryStore | None, Depends(get_store)], limit: Annotated[int, Query(ge=1, le=200)] = 50
    ) -> list[dict[str, Any]]:
        if store is None:
            raise HTTPException(status_code=503, detail={"error_code": "history_disabled", "message": "DB 설정 없음"})
        return [_item(row) for row in store.recent(limit)]

    @app.get("/api/history/{history_id}", tags=["history"], response_model=HistoryDetail, summary="이력 1건(답 전체)")
    def history_detail(history_id: int, store: Annotated[HistoryStore | None, Depends(get_store)]) -> dict[str, Any]:
        if store is None:
            raise HTTPException(status_code=503, detail={"error_code": "history_disabled", "message": "DB 설정 없음"})
        row = store.get(history_id)
        if row is None:
            raise HTTPException(status_code=404, detail={"error_code": "not_found", "message": "이력 없음"})
        return _item(row) | {"answer": row.answer}

    return app


app = create_app()
