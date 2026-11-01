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
    # 학습 전용: 홀드아웃 후보·평가 샘플에서 빠진다. 홀드아웃 템플릿의 기능 조합을 다른 문구로 학습에 채울 때 쓴다
    # (이 템플릿을 더해도 기존 템플릿의 홀드아웃 선택과 평가 샘플이 바뀌지 않는다).
    train_only: bool = False
    # 별도 평가 세트 전용: 학습에도, 기본 평가(eval.jsonl)와 홀드아웃 선택에도 들어가지 않는다(개수 표현 평가 세트가 쓴다)
    eval_only: bool = False
    # 호출 모양(도구·인자 이름)만으로 드러나지 않는 질의 기능(예: 한 종류 SMP의 최고일·최저일). 커버리지 점검에 쓴다
    feature: str = ""

    @property
    def holdout_group(self) -> str:
        return f"{self.group}:{self.stratum}" if self.stratum else self.group


TEMPLATES: dict[str, Template] = {}


def template(
    template_id: str,
    group: str,
    stratum: str = "",
    *,
    train_only: bool = False,
    eval_only: bool = False,
    feature: str = "",
) -> Callable[[Callable[[SlotSampler], Filled]], Callable]:
    def register(fn: Callable[[SlotSampler], Filled]) -> Callable[[SlotSampler], Filled]:
        if template_id in TEMPLATES:
            raise RuntimeError(f"템플릿 ID 중복: {template_id}")
        TEMPLATES[template_id] = Template(template_id, group, fn, stratum, train_only, eval_only, feature)
        return fn

    return register


def call(name: str, **arguments: Any) -> Call:
    return Call(name, {key: value for key, value in arguments.items() if value is not None})


def tidy(text: str) -> str:
    """빈 슬롯이 남긴 공백을 정리한다."""
    return " ".join(text.split())
