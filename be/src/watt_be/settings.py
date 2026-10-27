"""백엔드 설정. 환경변수를 읽는 유일한 곳."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    cors_origins: tuple[str, ...]
    agent_mode: str  # "inprocess" (지금) | "http" (서비스 분리 후)
    agent_url: str


def load_settings() -> Settings:
    env = os.environ
    origins = tuple(o.strip() for o in env.get("WATT_CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip())
    return Settings(
        cors_origins=origins,
        agent_mode=env.get("WATT_AGENT_MODE", "inprocess").strip() or "inprocess",
        agent_url=env.get("WATT_AGENT_URL", "").strip().rstrip("/"),
    )
