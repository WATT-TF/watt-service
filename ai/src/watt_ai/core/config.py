"""채점 경로 설정. 환경변수를 읽는 유일한 곳이다(판정기준: LLM 접속정보 하드코딩 금지).

현재 답 생성은 결정론적 계산만 쓰므로 LLM 설정이 비어 있어도 동작한다.
LLM 설명 계층을 붙일 때 여기서 읽은 값만 쓴다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class LLMSettings:
    base_url: str
    model: str
    api_key: str
    temperature: float
    timeout_s: float

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.model)


def llm_settings() -> LLMSettings:
    env = os.environ
    return LLMSettings(
        base_url=env.get("LLM_BASE_URL", "").strip().rstrip("/"),
        model=env.get("LLM_MODEL", "").strip(),
        api_key=env.get("LLM_API_KEY", "").strip(),
        temperature=float(env.get("LLM_TEMPERATURE") or 0),
        timeout_s=float(env.get("LLM_TIMEOUT_S") or 60),
    )
