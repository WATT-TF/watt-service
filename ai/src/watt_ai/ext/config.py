"""확장 경로 LLM 설정. `EXT_LLM_*`를 읽는 유일한 곳이다(채점 경로 `core/config.py`의 `LLM_*`와 분리).

    EXT_LLM_BASE_URL      OpenAI 호환 엔드포인트(…/v1). Ollama·vLLM(GPU)·furiosa-llm(RNGD) 공통
    EXT_LLM_MODEL         모델 이름(/v1/models id)
    EXT_LLM_API_KEY       키(없으면 비움)
    EXT_LLM_TEMPERATURE   비우면 LLM_TEMPERATURE, 그것도 비우면 0
    EXT_LLM_TIMEOUT_S     요청 제한 시간(초, 기본 120)
    EXT_LLM_EXTRA_BODY    요청 본문에 더할 JSON 객체(서버별 옵션, 예: {"reasoning_effort": "none"})

주소·키는 `.env`에만 둔다. 이 값들은 채점 경로에서 읽지 않는다.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ExtLLMSettings:
    base_url: str
    model: str
    api_key: str
    temperature: float
    timeout_s: float
    extra_body: dict[str, Any] = field(default_factory=dict)

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.model)


def ext_llm_settings(env: Mapping[str, str] | None = None) -> ExtLLMSettings:
    env = os.environ if env is None else env

    def get(name: str) -> str:
        return env.get(name, "").strip()

    extra = get("EXT_LLM_EXTRA_BODY")
    extra_body = json.loads(extra) if extra else {}
    if not isinstance(extra_body, dict):
        raise ValueError("EXT_LLM_EXTRA_BODY는 JSON 객체여야 한다")
    return ExtLLMSettings(
        base_url=get("EXT_LLM_BASE_URL").rstrip("/"),
        model=get("EXT_LLM_MODEL"),
        api_key=get("EXT_LLM_API_KEY"),
        temperature=float(get("EXT_LLM_TEMPERATURE") or get("LLM_TEMPERATURE") or 0),
        timeout_s=float(get("EXT_LLM_TIMEOUT_S") or 120),
        extra_body=extra_body,
    )
