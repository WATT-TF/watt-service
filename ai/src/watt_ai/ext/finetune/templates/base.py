"""템플릿 타입과 등록부."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ..slots import SlotSampler


@dataclass(frozen=True)
class Call:
    """정답 도구 호출 한 개. 값이 None인 인자는 넣지 않는다(선언 기본값과 같은 인자도 생략)."""

    name: str
    arguments: dict[str, Any]


Filled = tuple[str, list[Call]]
# 학습 목표는 두 번째 값 하나. 같은 답을 얻는 다른 타당한 계획이 있으면 세 번째 값으로 낸다(평가에서만 함께 인정).
FilledWithAlternatives = tuple[str, list[Call], list[list[Call]]]


@dataclass(frozen=True)
class Template:
    template_id: str
    group: str  # 분포·샘플링 묶음: 도구 이름, 복합 질의는 "mixed"
    fill: Callable[[SlotSampler], Filled | FilledWithAlternatives]
    stratum: str = ""  # 홀드아웃 묶음을 group보다 잘게 나눌 때(예: refuse 사유)

    @property
    def holdout_group(self) -> str:
        return f"{self.group}:{self.stratum}" if self.stratum else self.group


TEMPLATES: dict[str, Template] = {}


def template(template_id: str, group: str, stratum: str = "") -> Callable[[Callable[[SlotSampler], Filled]], Callable]:
    def register(fn: Callable[[SlotSampler], Filled]) -> Callable[[SlotSampler], Filled]:
        if template_id in TEMPLATES:
            raise RuntimeError(f"템플릿 ID 중복: {template_id}")
        TEMPLATES[template_id] = Template(template_id, group, fn, stratum)
        return fn

    return register


def call(name: str, **arguments: Any) -> Call:
    return Call(name, {key: value for key, value in arguments.items() if value is not None})


def tidy(text: str) -> str:
    """빈 슬롯이 남긴 공백을 정리한다."""
    return " ".join(text.split())
