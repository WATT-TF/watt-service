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
class Settings:
    cors_origins: tuple[str, ...]
    agent_mode: str  # "inprocess" (지금) | "http" (서비스 분리 후)
    agent_url: str
    ext_llm: ExtLLMSettings
    db: DBSettings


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
    )


def check_startup(settings: Settings) -> None:
    """api 기동 시 검사. 확장 모델이 비었을 때 채점 모델로 넘어가지 않고 멈춘다(ai 요청, 10/29)."""
    if not settings.ext_llm.model:
        raise SettingsError("EXT_LLM_MODEL이 비어 있습니다. 시연 앱은 확장 모델(EXT_LLM_*)로만 답합니다")
    if not settings.ext_llm.base_url:
        raise SettingsError("EXT_LLM_BASE_URL이 비어 있습니다")
