"""로그인과 요청한 사람 확인.

session: POST /api/auth/login 이 비밀번호(scrypt 해시)를 확인하고 서명된 세션 쿠키를 준다.
         요청마다 쿠키 서명·만료와 app.users(활성·세션 버전)를 확인한다.
dev:     WATT_DEV_USER 하나로 본다(로그인 없이 화면을 개발할 때).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace

from . import sessions
from .login_limit import LoginLimiter
from .passwords import DUMMY_HASH, verify_password
from .settings import AuthSettings
from .users import User, UserStore


@dataclass(frozen=True)
class AuthError(Exception):
    status: int
    code: str
    message: str
    retry_after_s: int | None = None  # 429 때만. 화면이 남은 시간을 보여 준다


UNAUTHENTICATED = AuthError(401, "unauthenticated", "로그인이 필요합니다")
BAD_CREDENTIALS = AuthError(401, "invalid_credentials", "아이디 또는 비밀번호가 맞지 않습니다")
TOO_MANY = AuthError(429, "too_many_attempts", "로그인 시도가 많습니다. 잠시 뒤 다시 시도하세요")
STORE_DOWN = AuthError(503, "user_store_unavailable", "사용자 조회 실패")


def login(
    login_id: str, password: str, auth: AuthSettings, store: UserStore | None, limiter: LoginLimiter
) -> tuple[User, str]:
    """맞으면 (사용자, 세션 쿠키 값). 없는 아이디와 틀린 비밀번호는 같은 오류·같은 시간으로 답한다."""
    now = time.time()
    if wait := limiter.retry_after(login_id, now):
        raise replace(TOO_MANY, retry_after_s=wait)
    if store is None:
        raise STORE_DOWN
    try:
        credential = store.find_credential(login_id)
    except Exception as exc:
        raise STORE_DOWN from exc
    ok = verify_password(password, credential.password_hash if credential else DUMMY_HASH)
    if credential is None or not ok:
        limiter.record_failure(login_id, now)
        raise BAD_CREDENTIALS
    limiter.reset(login_id)
    claims = sessions.SessionClaims(
        credential.user.id, credential.session_version, int(now + auth.session_hours * 3600)
    )
    return credential.user, sessions.issue(claims, auth.session_secret)


def current_user(token: str | None, auth: AuthSettings, store: UserStore | None) -> User:
    """세션 쿠키(또는 개발용 설정) → 활성 사용자. 아니면 401."""
    if auth.mode == "dev":
        return _dev_user(auth.dev_user, store)
    claims = sessions.read(token or "", auth.session_secret, int(time.time())) if auth.session_secret else None
    if claims is None or store is None:
        raise UNAUTHENTICATED
    try:
        user = store.find_session_user(claims.user_id, claims.version)
    except Exception as exc:
        raise STORE_DOWN from exc
    if user is None:
        raise UNAUTHENTICATED
    return user


def _dev_user(login_id: str, store: UserStore | None) -> User:
    if store is None:
        return User(None, login_id, login_id, None)
    try:
        user = store.find_active(login_id)
    except Exception as exc:
        raise STORE_DOWN from exc
    if user is None:
        raise AuthError(403, "forbidden", "WATT_DEV_USER가 등록되지 않았거나 막힌 사용자")
    return user
