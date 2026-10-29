"""채점 경로 설정. 환경변수를 읽는 유일한 곳이다(판정기준: LLM 접속정보 하드코딩 금지).

모델은 역할별로 따로 지정할 수 있다(1차 멘토링 확인: 도구 호출·서술·검증 모델 분리 허용,
모델을 쉽게 바꿔 끼울 수 있는 구조 요구 — docs/decisions/DEC-20261027-02).

    LLM_MODEL            기본 모델. 역할별 값이 비면 이것을 쓴다
    LLM_TOOL_MODEL       도구 계획(어떤 도구를 어떤 인자로 부를지)
    LLM_COMPOSER_MODEL   답변 서술(3문장 요약·해석). 숫자는 만들지 않는다
    LLM_VERIFIER_MODEL   서술 검증(선택)

평가자는 LLM_BASE_URL·LLM_MODEL·LLM_API_KEY·LLM_TEMPERATURE 4개만 넘길 수 있으므로,
역할별 값이 모두 비어 있어도 LLM_MODEL 하나로 동작해야 한다.
현재 답 생성은 결정론적 계산만 쓰므로 LLM 설정이 비어 있어도 동작한다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

ROLES = ("tool", "composer", "verifier")


class ConfigError(ValueError):
    """필수 환경변수가 비어 있을 때. 메시지에 비어 있는 변수 이름을 모두 적는다."""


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

    def require(self, role: str = "tool") -> LLMSettings:
        """LLM을 부르기 전에 호출한다. 비어 있는 필수 변수(LLM_BASE_URL·역할 모델)를 이름으로 알려 준다.

        비어 있어도 동작하는 경로(결정론 계산)는 이 함수를 부르지 않는다. LLM_API_KEY·LLM_TEMPERATURE는 기본값이 있어 필수가 아니다.
        """
        model = self.model_for(role)
        missing = [name for name, value in (("LLM_BASE_URL", self.base_url), ("LLM_MODEL", model)) if not value]
        if missing:
            raise ConfigError(
                f"LLM 설정이 비어 있음: {', '.join(missing)} (역할 {role}: LLM_{role.upper()}_MODEL 또는 LLM_MODEL 필요)"
            )
        return self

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
