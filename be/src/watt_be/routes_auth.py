"""로그인·로그아웃·공개 가입·지금 사용자(/api/auth/*, /api/me). 판단은 auth.py, 여기는 HTTP·쿠키만."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, StringConstraints

from . import auth
from .api_common import ErrorBody, auth_http, get_current_user, get_settings, get_user_store
from .auth import AuthError
from .passwords import MIN_LENGTH
from .sessions import COOKIE_NAME
from .settings import Settings
from .users import LOGIN_ID_PATTERN, User, UserStore

router = APIRouter(tags=["auth"])

_Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
_Team = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]


class Me(BaseModel):
    login_id: str
    name: str
    team: str | None


class LoginRequest(BaseModel):
    login_id: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class RegisterRequest(BaseModel):
    login_id: str = Field(pattern=LOGIN_ID_PATTERN, description="영문 소문자·숫자·._- 2~32자(첫 글자는 소문자·숫자)")
    name: _Text
    team: _Team | None = Field(default=None, description="소속(자유 입력, 비우면 없음)")
    password: str = Field(min_length=MIN_LENGTH, max_length=256)


def _me(user: User) -> dict[str, Any]:
    return {"login_id": user.login_id, "name": user.name, "team": user.team}


def _set_session(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(settings.auth.session_hours * 3600),
        httponly=True,
        secure=settings.auth.cookie_secure,
        samesite="strict",
        path="/",
    )


@router.post(
    "/api/auth/login",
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
    _set_session(response, token, settings)
    return _me(user)


@router.post(
    "/api/auth/register",
    status_code=201,
    response_model=Me,
    responses={code: {"model": ErrorBody} for code in (404, 409, 422, 429, 503)},
    summary="공개 가입. 만들면 바로 로그인(세션 쿠키). 같은 아이디 409, dev 모드 404",
)
def register_route(
    body: RegisterRequest,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    users: Annotated[UserStore | None, Depends(get_user_store)],
) -> dict[str, Any]:
    client = request.client.host if request.client else "unknown"
    try:
        user, token = auth.register(
            body.login_id, body.name, body.team or None, body.password,
            settings.auth, users, request.app.state.signup_limiter, client,
        )  # fmt: skip
    except AuthError as exc:
        raise auth_http(exc) from exc
    _set_session(response, token, settings)
    return _me(user)


@router.post("/api/auth/logout", status_code=204, summary="로그아웃(세션 쿠키 지움)")
def logout_route(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


@router.get(
    "/api/me",
    response_model=Me,
    responses={401: {"model": ErrorBody}},
    summary="지금 로그인한 사용자(상단바 이름·소속). 401이면 로그인 화면으로",
)
def me(user: Annotated[User, Depends(get_current_user)]) -> dict[str, Any]:
    return _me(user)
