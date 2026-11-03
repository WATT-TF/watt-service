"""LLM 서술의 숫자 가림·복원(P2-A02). 순수 함수만 둔다(LLM 호출은 `composer`).

템플릿 요약의 숫자·날짜·설비 ID를 `[[n]]` 자리표시자로 가려 LLM에 넘기고, LLM이 다시 쓴 문장에 원래 문자열을
되돌려 넣는다. 숫자는 템플릿(코드)에서만 온다(과제 규칙 1). 다음이면 서술을 버리고 템플릿을 쓴다.

    stray_digit          자리표시자 밖에 숫자가 있다(LLM이 숫자를 만들었다)
    unknown_placeholder  넘기지 않은 번호의 자리표시자가 있다
    dropped_placeholder  넘긴 자리표시자가 빠졌다(수치·기간을 잃는다)
    too_long             되돌린 문장이 06 스키마 상한을 넘는다
    empty                서술이 비었다
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .summary import MAX_SUMMARY_CHARS
from .trace import FACILITY_SHAPE

# 설비 ID를 먼저 잡아 ID 속 숫자를 따로 가리지 않는다. 날짜(2024-03-01)·쉼표 수(1,234.5)는 한 덩어리다
_SPAN = re.compile(rf"(?<![A-Za-z0-9]){FACILITY_SHAPE}(?![A-Za-z0-9])|\d+(?:[.,:-]\d+)*")
_PLACEHOLDER = re.compile(r"\[\[(\d+)\]\]")
_DIGIT = re.compile(r"\d")
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


@dataclass(frozen=True)
class Masked:
    text: str
    spans: tuple[str, ...]  # 자리표시자 n(1부터)의 원래 문자열


@dataclass(frozen=True)
class Restored:
    """`text`가 None이면 서술을 버린다. `reason`은 위 표의 코드."""

    text: str | None
    reason: str | None = None


def mask(summary: str) -> Masked:
    spans: list[str] = []

    def replace(match: re.Match[str]) -> str:
        spans.append(match.group(0))
        return f"[[{len(spans)}]]"

    return Masked(_SPAN.sub(replace, summary), tuple(spans))


def restore(reply: str, masked: Masked) -> Restored:
    text = " ".join(_THINK.sub("", reply).split())
    if not text:
        return Restored(None, "empty")
    if _DIGIT.search(_PLACEHOLDER.sub("", text)):
        return Restored(None, "stray_digit")
    used = {int(n) for n in _PLACEHOLDER.findall(text)}
    if any(n < 1 or n > len(masked.spans) for n in used):
        return Restored(None, "unknown_placeholder")
    if used != set(range(1, len(masked.spans) + 1)):
        return Restored(None, "dropped_placeholder")
    restored = _PLACEHOLDER.sub(lambda m: masked.spans[int(m.group(1)) - 1], text)
    if len(restored) > MAX_SUMMARY_CHARS:
        return Restored(None, "too_long")
    return Restored(restored)
