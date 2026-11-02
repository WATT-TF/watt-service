"""계획 시도 기록: 시도 하나(`Attempt`)와 문항 하나의 시도 전체(`Trace`, 추적 로그 재료). 흐름(`pipeline`)이 만든다."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .execution import ExecutedCall
from .planning import Plan
from .substitution import Replacement


@dataclass(frozen=True)
class Attempt:
    plan: Plan
    executed: tuple[ExecutedCall, ...]
    rejected: frozenset[int] = frozenset()  # 인자 검증이 지적해 실행하지 않은 호출 위치

    @property
    def errors(self) -> tuple[tuple[int, ExecutedCall], ...]:
        return tuple((i, e) for i, e in enumerate(self.executed) if not e.ok)

    @property
    def ran(self) -> tuple[ExecutedCall, ...]:
        """`rejected`를 뺀 호출."""
        return tuple(e for i, e in enumerate(self.executed) if i not in self.rejected)

    @property
    def tool_errors(self) -> tuple[tuple[int, ExecutedCall], ...]:
        """실제 도구 오류만. 인자 검증 지적은 차단 사유가 아니다(지적만으로 차단하지 않는다)."""
        return tuple((i, e) for i, e in self.errors if i not in self.rejected)


@dataclass(frozen=True)
class Trace:
    """계획 시도 기록(추적 로그 재료). `fallback_reason`: 예비 경로로 간 이유, 안 갔으면 None."""

    attempts: tuple[Attempt, ...] = ()
    fallback_reason: str | None = None
    replacements: tuple[Replacement, ...] = ()
    fallback_planned: bool = False  # 예비 경로 계획이 `attempts` 끝에 들어 있는지

    @property
    def replans(self) -> int:
        """주 계획기의 재계획 수(예비 경로 계획은 세지 않는다)."""
        return max(0, len(self.attempts) - 1 - int(self.fallback_planned))

    def to_dict(self) -> dict[str, Any]:
        """추적 로그용(DEC-20261027-03 `logs/` 명세의 plans·replans·fallback_reason + 대체 관계)."""
        final = self.attempts[-1].plan if self.attempts else None
        return {
            "plan_source": final.source if final else None,
            "model": final.model if final else "none",
            "prompt_version": final.prompt_version if final else "none",
            "fallback_reason": self.fallback_reason,
            "plans": [
                {
                    "source": a.plan.source,
                    "calls": [
                        {
                            "tool": e.call.tool,
                            "arguments": dict(e.call.args),
                            "ok": e.ok,
                            "error_code": None if e.ok else getattr(e.result, "code", None),
                            "error_message": None if e.ok else getattr(e.result, "message", None),
                        }
                        for e in a.executed
                    ],
                }
                for a in self.attempts
            ],
            "replans": self.replans,
            "replacements": [r.to_dict() for r in self.replacements],
        }
