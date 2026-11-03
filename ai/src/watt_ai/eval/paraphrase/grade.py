"""문항 하나 판정(순수 함수): 채점 경로 답을 정답 계획으로 만든 기준 답과 대조한다.

통과 = 답이 나왔고(06 검증 통과) status가 같고 기준 답의 figures가 모두 답에 있다(figure 추가는 허용, 이름은 보지 않는다).
정답 계획이 여럿이면 하나라도 맞으면 통과다. 예비 경로 사용은 통과와 따로 센다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FigureKey = tuple[Any, ...]


@dataclass(frozen=True)
class Outcome:
    """실행 한 번의 결과(답 또는 차단)."""

    status: str | None
    figures: frozenset[FigureKey]
    error_code: str | None
    plan_source: str | None
    fallback_reason: str | None
    model: str
    prompt_version: str
    calls: tuple[Mapping[str, Any], ...]  # 마지막 계획의 호출(tool·arguments)
    latency_ms: int = 0


def figure_key(figure: Mapping[str, Any]) -> FigureKey:
    """이름은 빼고 값·단위·설비·기간으로 맞춘다. 같은 값을 다른 도구로 구하면 이름만 다르다(최솟값 ↔ 순위 날짜)."""
    value = figure.get("value")
    if isinstance(value, float):
        value = round(value, 6)
    keys = ("unit", "facility_id", "period_start", "period_end")
    return (*(figure.get(k) for k in keys), value)


def _from_trace(trace: Mapping[str, Any] | None) -> dict[str, Any]:
    trace = trace or {}
    plans = trace.get("plans") or []
    last = plans[-1]["calls"] if plans else []
    return {
        "plan_source": trace.get("plan_source"),
        "fallback_reason": trace.get("fallback_reason"),
        "model": trace.get("model") or "none",
        "prompt_version": trace.get("prompt_version") or "none",
        "calls": tuple({"tool": c["tool"], "arguments": c["arguments"]} for c in last),
    }


def from_answer(answer: Mapping[str, Any], trace: Mapping[str, Any] | None, latency_ms: int = 0) -> Outcome:
    figures = frozenset(figure_key(f) for f in answer.get("figures") or [])
    return Outcome(answer.get("status"), figures, None, latency_ms=latency_ms, **_from_trace(trace))


def from_error(code: str, trace: Mapping[str, Any] | None, latency_ms: int = 0) -> Outcome:
    return Outcome(None, frozenset(), code, latency_ms=latency_ms, **_from_trace(trace))


@dataclass(frozen=True)
class Grade:
    passed: bool
    reason: str  # ok · error · status · figures · reference_error
    fallback: bool


def used_fallback(outcome: Outcome) -> bool:
    return outcome.plan_source == "rules" or outcome.fallback_reason is not None


def grade(outcome: Outcome, references: Sequence[Outcome]) -> Grade:
    fallback = used_fallback(outcome)
    usable = [r for r in references if r.error_code is None]
    if not usable:
        return Grade(False, "reference_error", fallback)
    if outcome.error_code is not None:
        return Grade(False, "error", fallback)
    same_status = [r for r in usable if r.status == outcome.status]
    if not same_status:
        return Grade(False, "status", fallback)
    if any(r.figures <= outcome.figures for r in same_status):
        return Grade(True, "ok", fallback)
    return Grade(False, "figures", fallback)
