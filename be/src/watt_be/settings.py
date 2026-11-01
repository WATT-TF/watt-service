"""백엔드 설정. 환경변수를 읽는 유일한 곳."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, replace

from watt_ai.ext.config import ExtLLMSettings as PlannerLLMSettings
from watt_ai.ext.config import ext_llm_settings
from watt_ai.ext.devcore.prompt import prompt_version

PLANNERS = ("rule", "llm")
# 계획 1회 제한 시간 기본값. core.pipeline 은 계획을 최대 2번 하고 FE 는 120초에 끊으므로 120초보다 짧게 둔다
PLAN_TIMEOUT_S = 50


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
    planner: str  # "rule": 규칙 기반 core(LLM 없음) | "llm": 확장 LLM 계획기(ExtAgent, 1단계 계획 실패면 규칙 기반)
    ext_llm: ExtLLMSettings
    ext_planner: PlannerLLMSettings  # ExtAgent 가 쓰는 EXT_LLM_* 전체(온도·제한 시간·EXTRA_BODY 포함)
    plan_prompt_version: str  # EXT_PLAN_PROMPT_VERSION(비우면 devcore 기본 plan_v2). 모델의 학습 판과 같아야 한다
    db: DBSettings
    auth: AuthSettings
    replay_mode: str = (
        "off"  # WATT_REPLAY_MODE. on: 리플레이 시계(replay.v_clock) / off: 비상 경로(일반 모드, 기준일 고정)
    )


def _planner_llm(env: Mapping[str, str]) -> PlannerLLMSettings:
    try:
        planner = ext_llm_settings(env)
    except ValueError as exc:  # EXT_LLM_EXTRA_BODY 형식 오류
        raise SettingsError(str(exc)) from exc
    return replace(planner, timeout_s=float(env.get("EXT_LLM_TIMEOUT_S") or PLAN_TIMEOUT_S))


def load_settings() -> Settings:
    env = os.environ
    origins = tuple(o.strip() for o in env.get("WATT_CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip())
    return Settings(
        cors_origins=origins,
        agent_mode=env.get("WATT_AGENT_MODE", "inprocess").strip() or "inprocess",
        agent_url=env.get("WATT_AGENT_URL", "").strip().rstrip("/"),
        planner=env.get("WATT_AGENT_PLANNER", "rule").strip() or "rule",
        ext_llm=ExtLLMSettings(
            base_url=env.get("EXT_LLM_BASE_URL", "").strip().rstrip("/"),
            model=env.get("EXT_LLM_MODEL", "").strip(),
            api_key=env.get("EXT_LLM_API_KEY", "").strip(),
        ),
        ext_planner=_planner_llm(env),
        plan_prompt_version=env.get("EXT_PLAN_PROMPT_VERSION", "").strip(),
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
        replay_mode=env.get("WATT_REPLAY_MODE", "off").strip().lower() or "off",
    )


def check_startup(settings: Settings) -> None:
    """api 기동 시 검사. 확장 모델이 비었을 때 채점 모델로 넘어가지 않고 멈춘다(ai 요청, 10/29)."""
    if not settings.ext_llm.model:
        raise SettingsError("EXT_LLM_MODEL이 비어 있습니다. 시연 앱은 확장 모델(EXT_LLM_*)로만 답합니다")
    if not settings.ext_llm.base_url:
        raise SettingsError("EXT_LLM_BASE_URL이 비어 있습니다")
    if settings.replay_mode not in ("on", "off"):
        raise SettingsError(f"WATT_REPLAY_MODE는 on 또는 off입니다: {settings.replay_mode}")
    if settings.planner not in PLANNERS:
        raise SettingsError(f"WATT_AGENT_PLANNER는 rule 또는 llm입니다: {settings.planner}")
    if settings.planner == "llm":
        try:
            prompt_version({"EXT_PLAN_PROMPT_VERSION": settings.plan_prompt_version})
        except ValueError as exc:
            raise SettingsError(str(exc)) from exc
    auth = settings.auth
    if auth.mode not in ("session", "dev"):
        raise SettingsError(f"WATT_AUTH_MODE는 session 또는 dev입니다: {auth.mode}")
    if auth.mode == "session" and len(auth.session_secret) < 32:
        raise SettingsError("WATT_SESSION_SECRET이 비었거나 짧습니다(32자 이상, 예: openssl rand -hex 32)")
    if auth.mode == "dev" and not auth.dev_user:
        raise SettingsError("WATT_AUTH_MODE=dev에는 WATT_DEV_USER가 필요합니다")
