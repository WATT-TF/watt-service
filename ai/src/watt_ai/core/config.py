"""채점 경로 설정. 환경변수를 읽는 유일한 곳이다(판정기준: LLM 접속정보 하드코딩 금지).

모델은 역할별로 따로 지정할 수 있다(1차 멘토링 확인: 도구 호출·서술·검증 모델 분리 허용,
모델을 쉽게 바꿔 끼울 수 있는 구조 요구 — docs/decisions/DEC-20261027-02).

    LLM_MODEL            기본 모델. 역할별 값이 비면 이것을 쓴다
    LLM_TOOL_MODEL       도구 계획(어떤 도구를 어떤 인자로 부를지)
    LLM_COMPOSER_MODEL   답변 서술(3문장 요약·해석). 숫자는 만들지 않는다
    LLM_VERIFIER_MODEL   서술 검증(선택)

역할별 값이 모두 비어 있어도 LLM_MODEL 하나로 동작한다. 서술은 LLM_COMPOSER_MODEL이 비면 템플릿이다
(채점용 구성은 템플릿 — docs/decisions/DEC-20261103-02).
LLM_BASE_URL·LLM_MODEL이 비면 도구 계획은 예비 경로(규칙 해석기)로 간다(`service.UnconfiguredPlanner`).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

ROLES = ("tool", "composer", "verifier")


@dataclass(frozen=True)
class LLMSettings:
    base_url: str
    model: str
    api_key: str
    temperature: float
    timeout_s: float
    role_models: dict[str, str]

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.model)

    def model_for(self, role: str) -> str:
        """역할별 모델. 지정이 없으면 기본 모델(LLM_MODEL)."""
        if role not in ROLES:
            raise ValueError(f"unknown LLM role: {role}")
        return self.role_models.get(role) or self.model


def llm_settings() -> LLMSettings:
    env = os.environ
    return LLMSettings(
        base_url=env.get("LLM_BASE_URL", "").strip().rstrip("/"),
        model=env.get("LLM_MODEL", "").strip(),
        api_key=env.get("LLM_API_KEY", "").strip(),
        temperature=float(env.get("LLM_TEMPERATURE") or 0),
        timeout_s=float(env.get("LLM_TIMEOUT_S") or 60),
        role_models={role: env.get(f"LLM_{role.upper()}_MODEL", "").strip() for role in ROLES},
    )
