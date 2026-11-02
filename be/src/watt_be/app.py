"""FastAPI 앱.

    uv run --package watt-be uvicorn watt_be.app:app --reload

응답 본문은 06 답변 스키마 그대로다(검증은 ai 쪽에서 끝난 상태로 온다).
질의는 모두 DB app.qa_history 에 누가 물었는지와 함께 남기고, 이력 id는 응답 헤더 X-Watt-History-Id 로 준다.
누가 물었는지는 로그인(POST /api/auth/login) 뒤 서명된 세션 쿠키로 확인한다(auth.py). 회원가입은 없고
계정은 관리자가 make user-add 로 만든다.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from watt_contracts import SCHEMA_VERSION

from . import (
    auth,
    routes_alarms,
    routes_catalog,
    routes_dashboard,
    routes_documents,
    routes_logs,
    routes_queries,
    routes_reports,
)
from .api_common import (  # get_agent·get_current_user 는 테스트가 여기서 가져다 바꿔 끼운다
    ErrorBody,
    auth_http,
    get_agent,
    get_current_user,
    get_settings,
    get_store,
    get_user_store,
)
from .auth import AuthError
from .catalog import PgDataCatalog
from .deps import check_db, check_ext_llm
from .documents import PgDocumentStore
from .history import HistoryStore, PgHistoryStore, QaRecord, StoredRecord
from .login_limit import LoginLimiter
from .logs import PgLogStore
from .ports import AgentFailure, AgentPort
from .replay_clock import PgReplayClock
from .report_alerts import PgReportAlerts
from .report_store import PgReportStore
from .reports import ReportService
from .sessions import COOKIE_NAME
from .settings import Settings, check_startup, load_settings
from .users import PgUserStore, User, UserStore

__all__ = ["app", "create_app", "get_agent", "get_current_user"]

log = logging.getLogger("watt_be")

# 오류 코드 → HTTP 상태
_STATUS = {"not_implemented": 501, "schema_invalid": 502, "other_error": 500, "history_unavailable": 503}
HISTORY_HEADER = "X-Watt-History-Id"


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4096, description="자연어 질의")
    query_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$", description="없으면 UUID")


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
    user_login: str = Field(description="물은 사람 로그인 ID")
    user_name: str = Field(description="물은 사람 이름(질의 시점)")
    user_team: str | None = Field(description="물은 사람 소속(질의 시점)")
    auth_method: str = Field(description="session(로그인) | dev(로그인 없이 기록, 개발용)")


class HistoryDetail(HistoryItem):
    answer: dict[str, Any] | None = Field(description="06 답 전체")


class Me(BaseModel):
    login_id: str
    name: str
    team: str | None


class LoginRequest(BaseModel):
    login_id: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


def _me(user: User) -> dict[str, Any]:
    return {"login_id": user.login_id, "name": user.name, "team": user.team}


def _item(row: StoredRecord) -> dict[str, Any]:
    out = {k: getattr(row, k) for k in HistoryItem.model_fields}
    return out | {"created_at": row.created_at.isoformat()}


async def _bad_request(_request: Request, exc: Exception) -> JSONResponse:
    """입력 형식 오류도 명세의 오류 모양({detail: {error_code, message}})으로 준다."""
    errors = exc.errors() if isinstance(exc, RequestValidationError) else []
    first = errors[0] if errors else {}
    where = ".".join(str(part) for part in first.get("loc", ()) if part != "body")
    message = f"{where}: {first.get('msg', '')}" if where else str(first.get("msg", "입력이 맞지 않습니다"))
    return JSONResponse(status_code=422, content={"detail": {"error_code": "bad_request", "message": message}})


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
    app.state.users = PgUserStore(settings.db) if settings.db.enabled else None
    app.state.catalog = PgDataCatalog(settings.db) if settings.db.enabled else None
    app.state.documents = PgDocumentStore(settings.db) if settings.db.enabled else None
    app.state.logs = PgLogStore(settings.db) if settings.db.enabled else None
    app.state.report_store = PgReportStore(settings.db) if settings.db.enabled else None
    app.state.replay_clock = PgReplayClock(settings.db) if settings.db.enabled else None
    app.state.reports = (ReportService(app.state.report_store, PgReportAlerts(settings.db))
                         if app.state.report_store is not None else None)  # fmt: skip
    app.state.limiter = LoginLimiter()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["*"],
        expose_headers=[HISTORY_HEADER],
    )
    app.add_exception_handler(RequestValidationError, _bad_request)
    app.include_router(routes_queries.router)
    app.include_router(routes_catalog.router)
    app.include_router(routes_reports.router)
    app.include_router(routes_documents.router)
    app.include_router(routes_logs.router)
    app.include_router(routes_alarms.router)
    app.include_router(routes_dashboard.router)

    @app.get("/api/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok", "answer_schema": SCHEMA_VERSION}

    @app.get("/api/health/deps", tags=["system"], summary="DB·확장 LLM 연결 점검(시연 전 확인용)")
    def health_deps(
        settings: Annotated[Settings, Depends(get_settings)],
        store: Annotated[HistoryStore | None, Depends(get_store)],
        users: Annotated[UserStore | None, Depends(get_user_store)],
    ) -> dict[str, Any]:
        checks = {"db": check_db(store), "users": check_db(users), "ext_llm": check_ext_llm(settings.ext_llm)}
        ok = all(c["status"] == "ok" for c in checks.values())
        return {"status": "ok" if ok else "degraded", "auth_mode": settings.auth.mode, **checks}

    @app.post(
        "/api/auth/login",
        tags=["auth"],
        response_model=Me,
        responses={code: {"model": ErrorBody} for code in (401, 429, 503)},
        summary="로그인. 맞으면 세션 쿠키(httpOnly)를 준다",
    )
    def login_route(
        body: LoginRequest,
        request: Request,
        response: Response,
        settings: Annotated[Settings, Depends(get_settings)],
        users: Annotated[UserStore | None, Depends(get_user_store)],
    ) -> dict[str, Any]:
        try:
            user, token = auth.login(body.login_id, body.password, settings.auth, users, request.app.state.limiter)
        except AuthError as exc:
            raise auth_http(exc) from exc
        response.set_cookie(
            COOKIE_NAME,
            token,
            max_age=int(settings.auth.session_hours * 3600),
            httponly=True,
            secure=settings.auth.cookie_secure,
            samesite="strict",
            path="/",
        )
        return _me(user)

    @app.post("/api/auth/logout", tags=["auth"], status_code=204, summary="로그아웃(세션 쿠키 지움)")
    def logout_route(response: Response) -> None:
        response.delete_cookie(COOKIE_NAME, path="/")

    @app.get(
        "/api/me",
        tags=["auth"],
        response_model=Me,
        responses={401: {"model": ErrorBody}},
        summary="지금 로그인한 사용자(상단바 이름·소속). 401이면 로그인 화면으로",
    )
    def me(user: Annotated[User, Depends(get_current_user)]) -> dict[str, Any]:
        return _me(user)

    @app.post(
        "/api/ask",
        tags=["qa"],
        responses={code: {"model": ErrorBody} for code in (401, 403, 500, 501, 502, 503)},
        summary="질의 1건에 06 스키마 답을 돌려주고 이력에 남긴다",
    )
    def ask(
        body: AskRequest,
        response: Response,
        agent: Annotated[AgentPort, Depends(get_agent)],
        settings: Annotated[Settings, Depends(get_settings)],
        store: Annotated[HistoryStore | None, Depends(get_store)],
        user: Annotated[User, Depends(get_current_user)],
    ) -> dict[str, Any]:
        query_id = body.query_id or str(uuid.uuid4())
        started = time.perf_counter()
        base = {
            "query_id": query_id,
            "question": body.question,
            "user": user,
            "auth_method": settings.auth.mode,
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
        store: Annotated[HistoryStore | None, Depends(get_store)],
        _user: Annotated[User, Depends(get_current_user)],
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> list[dict[str, Any]]:
        if store is None:
            raise HTTPException(status_code=503, detail={"error_code": "history_disabled", "message": "DB 설정 없음"})
        return [_item(row) for row in store.recent(limit)]

    @app.get("/api/history/{history_id}", tags=["history"], response_model=HistoryDetail, summary="이력 1건(답 전체)")
    def history_detail(
        history_id: int,
        store: Annotated[HistoryStore | None, Depends(get_store)],
        _user: Annotated[User, Depends(get_current_user)],
    ) -> dict[str, Any]:
        if store is None:
            raise HTTPException(status_code=503, detail={"error_code": "history_disabled", "message": "DB 설정 없음"})
        row = store.get(history_id)
        if row is None:
            raise HTTPException(status_code=404, detail={"error_code": "not_found", "message": "이력 없음"})
        return _item(row) | {"answer": row.answer}

    return app


app = create_app()
