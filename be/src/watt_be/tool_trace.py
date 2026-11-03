"""ai 추적 기록(core Trace.to_dict: plans[].calls[])을 질의 이력 run_log·검증로그(L3) 도구 호출 표로 바꾼다. 순수 함수.

- 도구 호출 표(tool_calls)는 답에 쓰인 계획의 성공한 호출만: 1단계 마지막 계획 + 결과 기반 후속 계획
  (추적 기록 끝에 follow_ups 개). 후속 단계가 실패했으면 답은 1단계 결과만 쓰므로 1단계 마지막 계획만.
- 근거 행 수·걸린 시간은 추적 기록에 없어 None 이다(지어내지 않는다). 근거 행 수는 답의 evidence 에 따로 있다.
- 실패한 호출·앞선 계획은 run_log 의 plans 에 그대로 남긴다(추적성). 인자는 계획 인자 그대로다(도구 결과 값 없음).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

_KEEP = ("plan_source", "fallback_reason", "replans", "follow_ups", "follow_up_failed")


def used_plans(trace: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """답에 쓰인 계획들(시도 순서 그대로)."""
    plans = list(trace.get("plans") or [])
    if not plans:
        return []
    follow_ups = int(trace.get("follow_ups") or 0)
    stage_one = len(plans) - follow_ups - 1
    if stage_one < 0:  # 기록이 어긋나면 마지막 계획만 본다
        return plans[-1:]
    return plans[stage_one : stage_one + 1] if trace.get("follow_up_failed") else plans[stage_one:]


def tool_calls(trace: Mapping[str, Any]) -> list[dict[str, Any]]:
    """L3 도구 호출 표 한 줄씩: 도구·인자·계획 출처. 행 수·시간은 None."""
    return [
        {
            "tool": call["tool"],
            "args": dict(call.get("arguments") or {}),
            "plan_source": plan.get("source"),
            "row_count": None,
            "ms": None,
        }
        for plan in used_plans(trace)
        for call in plan.get("calls") or []
        if call.get("ok")
    ]


def run_log(trace: Mapping[str, Any] | None) -> dict[str, Any]:
    """qa_history.run_log 에 더할 칸. 추적 기록이 없으면(ai 가 못 넘김) 빈 dict."""
    if not trace:
        return {}
    return {
        **{k: trace.get(k) for k in _KEEP},
        "plans": list(trace.get("plans") or []),
        "tool_calls": tool_calls(trace),
    }
