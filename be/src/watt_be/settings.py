"""백엔드 설정. 환경변수를 읽는 유일한 곳."""

from __future__ import annotations

import os
from dataclasses import dataclass


class SettingsError(RuntimeError):
    """api 기동에 필요한 설정이 비어 있음."""


@dataclass(frozen=True)
class ExtLLMSettings:
    """확장 경로 LLM(EXT_LLM_*). 시연 앱은 채점 키·모델(LLM_*)을 쓰지 않는다 — DEC-20261028-02."""

    base_url: str
    model: str
    api_key: str


@dataclass(frozen=True)
class DBSettings:
    """질의 이력 DB(watt_app 계정). 비밀번호가 비면 이력 저장을 끈다(호스트에서 DB 없이 개발할 때)."""

    host: str
    port: int
    name: str
    user: str
    password: str

    @property
    def enabled(self) -> bool:
        return bool(self.password)


@dataclass(frozen=True)
class AuthSettings:
    """누가 물었는지. session: 로그인 화면 → 서명된 세션 쿠키. dev: 개발용 사용자 하나(로그인 없음)."""

    mode: str  # "session" | "dev"
    session_secret: str
    session_hours: float
    cookie_secure: bool  # HTTPS 로 열 때 true
    dev_user: str


@dataclass(frozen=True)
class Settings:
    cors_origins: tuple[str, ...]
    agent_mode: str  # "inprocess" (지금) | "http" (서비스 분리 후)
    agent_url: str
    ext_llm: ExtLLMSettings
    db: DBSettings
    auth: AuthSettings


def load_settings() -> Settings:
    env = os.environ
    origins = tuple(o.strip() for o in env.get("WATT_CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip())
    return Settings(
        cors_origins=origins,
        agent_mode=env.get("WATT_AGENT_MODE", "inprocess").strip() or "inprocess",
        agent_url=env.get("WATT_AGENT_URL", "").strip().rstrip("/"),
        ext_llm=ExtLLMSettings(
            base_url=env.get("EXT_LLM_BASE_URL", "").strip().rstrip("/"),
            model=env.get("EXT_LLM_MODEL", "").strip(),
            api_key=env.get("EXT_LLM_API_KEY", "").strip(),
        ),
        db=DBSettings(
            host=env.get("WATT_DB_HOST", "localhost").strip() or "localhost",
            port=int(env.get("WATT_DB_PORT") or 5432),
            name=env.get("WATT_DB_NAME", "watt_local").strip() or "watt_local",
            user=env.get("WATT_APP_DB_USER", "watt_app").strip() or "watt_app",
            password=env.get("WATT_APP_DB_PASSWORD", ""),
        ),
        auth=AuthSettings(
            mode=env.get("WATT_AUTH_MODE", "session").strip() or "session",
            session_secret=env.get("WATT_SESSION_SECRET", "").strip(),
            session_hours=float(env.get("WATT_SESSION_HOURS") or 8),
            cookie_secure=env.get("WATT_COOKIE_SECURE", "").strip().lower() in ("1", "true", "yes"),
            dev_user=env.get("WATT_DEV_USER", "").strip(),
        ),
    )


def check_startup(settings: Settings) -> None:
    """api 기동 시 검사. 확장 모델이 비었을 때 채점 모델로 넘어가지 않고 멈춘다(ai 요청, 10/29)."""
    if not settings.ext_llm.model:
        raise SettingsError("EXT_LLM_MODEL이 비어 있습니다. 시연 앱은 확장 모델(EXT_LLM_*)로만 답합니다")
    if not settings.ext_llm.base_url:
        raise SettingsError("EXT_LLM_BASE_URL이 비어 있습니다")
    auth = settings.auth
    if auth.mode not in ("session", "dev"):
        raise SettingsError(f"WATT_AUTH_MODE는 session 또는 dev입니다: {auth.mode}")
    if auth.mode == "session" and len(auth.session_secret) < 32:
        raise SettingsError("WATT_SESSION_SECRET이 비었거나 짧습니다(32자 이상, 예: openssl rand -hex 32)")
    if auth.mode == "dev" and not auth.dev_user:
        raise SettingsError("WATT_AUTH_MODE=dev에는 WATT_DEV_USER가 필요합니다")
