"""라우터들이 같이 쓰는 의존성·오류 모양. 테스트는 이 함수들을 dependency_overrides 로 바꿔 끼운다."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Cookie, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import auth, basis
from .auth import AuthError
from .catalog import DataCatalog
from .documents import DocumentStore
from .history import HistoryStore
from .logs import LogStore
from .ports import AgentPort, ExtAgent, InProcessAgent
from .replay_alarms import ReplayAlarmSource
from .replay_clock import ReplayClock, ReplayClockSource, ReplayUnavailable
from .report_store import ReportStore
from .reports import ReportService
from .sessions import COOKIE_NAME
from .settings import Settings
from .users import User, UserStore


class ScopePeriod(BaseModel):
    start: str
    end: str


class AnswerScope(BaseModel):
    """화면에 보일 대상 범위(답·문서가 다룬 설비·기간). 질문 답은 figures 에서 be 가 뽑는다."""

    facility_ids: list[str] | None = Field(
        description="[] = 전체 설비. null = 다룬 설비를 모름(설비 2기 이상을 질문 글에만 쓴 답 등)"
    )
    period: ScopePeriod | None


class ErrorBody(BaseModel):
    error_code: str
    message: str
    retry_after_s: int | None = None  # 429(로그인 잠김)일 때 풀릴 때까지 남은 초. Retry-After 헤더와 같다


def http_error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"error_code": code, "message": message})


def auth_http(exc: AuthError) -> HTTPException:
    detail: dict[str, Any] = {"error_code": exc.code, "message": exc.message}
    if exc.retry_after_s is None:
        return HTTPException(status_code=exc.status, detail=detail)
    detail["retry_after_s"] = exc.retry_after_s
    return HTTPException(exc.status, detail=detail, headers={"Retry-After": str(exc.retry_after_s)})


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_agent(settings: Annotated[Settings, Depends(get_settings)]) -> AgentPort:
    """요청마다 새로 만든다(ExtAgent 가 그 요청의 run_log 를 들고 있다). WATT_AGENT_PLANNER 로 고른다."""
    if settings.planner == "llm":
        return ExtAgent(settings.ext_planner, settings.plan_prompt_version)
    return InProcessAgent()


def get_store(request: Request) -> HistoryStore | None:
    return request.app.state.store


def get_user_store(request: Request) -> UserStore | None:
    return request.app.state.users


def get_catalog(request: Request) -> DataCatalog | None:
    return request.app.state.catalog


def get_documents(request: Request) -> DocumentStore | None:
    return request.app.state.documents


def get_logs(request: Request) -> LogStore | None:
    return request.app.state.logs


def get_replay_clock(request: Request) -> ReplayClockSource | None:
    return request.app.state.replay_clock


def get_replay_alarms(request: Request) -> ReplayAlarmSource | None:
    return request.app.state.replay_alarms


def get_replay_state(
    settings: Annotated[Settings, Depends(get_settings)],
    source: Annotated[ReplayClockSource | None, Depends(get_replay_clock)],
) -> ReplayClock | None:
    """WATT_REPLAY_MODE=on 이면 리플레이 시계, off 면 None. on 인데 읽지 못하면 503(비상 경로는 off 로 전환)."""
    if settings.replay_mode != "on":
        return None
    if source is None:
        raise http_error(503, "replay_unavailable", "DB 설정 없음")
    try:
        return source.clock()
    except ReplayUnavailable as exc:
        raise http_error(503, "replay_unavailable", str(exc)) from exc


def get_clock(state: Annotated[ReplayClock | None, Depends(get_replay_state)]) -> basis.Clock:
    """지금 시계(basis.py). 일반 모드면 고정 기준일."""
    return basis.replay_clock(state) if state is not None else basis.NORMAL


def get_report_store(request: Request) -> ReportStore | None:
    return request.app.state.report_store


def get_report_service(request: Request) -> ReportService | None:
    return request.app.state.reports


def get_current_user(
    settings: Annotated[Settings, Depends(get_settings)],
    users: Annotated[UserStore | None, Depends(get_user_store)],
    session: Annotated[str | None, Cookie(alias=COOKIE_NAME, include_in_schema=False)] = None,
) -> User:
    try:
        return auth.current_user(session, settings.auth, users)
    except AuthError as exc:
        raise auth_http(exc) from exc


def require_store(store: HistoryStore | None) -> HistoryStore:
    if store is None:
        raise http_error(503, "history_disabled", "DB 설정 없음")
    return store
