"""답을 내지 못한 사유(멘토 답변, DEC-20261027-02): 코드 + 사람이 읽는 문장 한 줄. stderr `message`와 `logs/`에 같이 쓴다.

문장은 정해 둔 문구, 검증 규칙 코드, 시도 기록에서 등록된 값(도구 이름·오류 코드·지표·연산자·숫자 임계값·마스터의 설비 ID)으로만 만든다.
예외 원문·검증 메시지 원문은 넣지 않는다(경로나 답의 값이 섞일 수 있다). LLM이 쓴 문자열은 등록된 값일 때만 옮긴다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from watt_data.query import metrics as m
from watt_data.query import registry
from watt_data.query.common import ToolError

from .attempts import Trace
from .execution import ExecutedCall

TOOL_NAMES = frozenset(d["function"]["name"] for d in registry.declarations())
_PLANNER = {
    "connection": "계획 모델에 연결하지 못했고",
    "timeout": "계획 모델 응답 시간이 초과됐고",
    "bad_response": "계획 모델 응답을 해석하지 못했고",
    "empty_plan": "계획 모델이 도구를 고르지 않았고",
    "tool_error": "도구 호출이 실패했고",
}
_VALIDATION = {
    "schema_invalid": "06 스키마",
    "not_traceable": "수치 추적",
    "caveats_invalid": "한계 표시 일관성",
}
DROPPED_REQUEST = "request_dropped"
MAX_THRESHOLD = 1e12  # 넘으면(무한대·아주 큰 정수 포함) LLM 인자를 문장에 옮기지 않는다
SCOPE_INCOMPLETE = "facility_scope_incomplete"


@dataclass(frozen=True)
class BlockReason:
    code: str
    text: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "text": self.text}


INTERNAL_ERROR = BlockReason("internal_error", "예상하지 못한 내부 오류로 답을 만들지 못했습니다.")
OUTPUT_CONFLICT = BlockReason("output_conflict", "같은 이름의 답 파일이 이미 있어 새 답을 쓰지 않았습니다.")
WRITE_FAILED = BlockReason("write_failed", "답 파일을 쓰지 못했습니다.")


def describe(code: str, trace: Trace, kind: str | None = None, rule_errors: tuple[str, ...] = ()) -> BlockReason:
    """흐름 실패(`PipelineError`의 code·kind·검증 사유)와 시도 기록 → 사유."""
    if code in _VALIDATION:
        text = f"답이 {_VALIDATION[code]} 검증을 통과하지 못해 출력하지 않았습니다"
        codes = ", ".join(dict.fromkeys(error.split(":", 1)[0] for error in rule_errors))
        return BlockReason("validation_failed", f"{text}({codes})." if codes else f"{text}.")
    if code == SCOPE_INCOMPLETE:
        missing = ", ".join(rule_errors)
        text = f"질문의 설비 수를 모두 계산하지 못해(빠진 설비: {missing}) 일부 설비 값을 답으로 내지 않았습니다."
        return BlockReason(SCOPE_INCOMPLETE, text)
    if code == "not_implemented":
        missing = [c for c in _failed_calls(trace) if getattr(c.result, "code", None) == "not_implemented"]
        tool = _tool_name(missing[0]) if missing else "요청한"
        return BlockReason("tool_not_implemented", f"{tool} 도구가 구현되지 않아 답을 만들지 못했습니다.")
    if code == "tool_error":
        return _tool_error(trace, kind)
    if code == "no_calls":
        text = f"{_lead(trace)}질문에서 조회할 기간이나 항목을 읽지 못해 도구 호출을 정하지 못했습니다."
        return BlockReason("no_plan", text)
    if code == "plan_unavailable":
        return BlockReason("plan_unavailable", "계획 모델이 계획을 내지 못했고 대신할 예비 계획이 없습니다.")
    return INTERNAL_ERROR


def _lead(trace: Trace) -> str:
    lead = _PLANNER.get(trace.fallback_reason or "")
    return f"{lead} " if lead else ""


def _tool_error(trace: Trace, kind: str | None) -> BlockReason:
    if kind == DROPPED_REQUEST:
        return BlockReason(DROPPED_REQUEST, "예비 계획이 앞 시도의 요청 일부를 잇지 못해 일부만 답하지 않았습니다.")
    failed = _failed_calls(trace)
    if not failed:
        return BlockReason("tool_error", "도구 호출이 실패했고 대신할 계획이 없어 답을 만들지 못했습니다.")
    item = failed[0]
    error = item.result.code if isinstance(item.result, ToolError) else "오류"
    if item.call.args.get("condition_metric") is not None:
        text = (
            f"{_condition(item.call.args)} 호출이 실패했고({error}) 대신할 계획이 없어 조건 없는 값을 내지 않았습니다."
        )
        return BlockReason("condition_call_failed", text)
    text = f"{_tool_name(item)} 호출이 실패했고({error}) 대신할 계획이 없어 일부만 답하지 않았습니다."
    return BlockReason("tool_error", text)


def _tool_name(item: ExecutedCall) -> str:
    return item.call.tool if item.call.tool in TOOL_NAMES else "등록되지 않은 도구"


def _condition(args: Any) -> str:
    """조건 호출 표시. 등록된 지표·연산자와 유한한 숫자 임계값이 모두 맞을 때만 값을 옮긴다."""
    metric, operator, threshold = args.get("condition_metric"), args.get("operator"), args.get("threshold")
    number = isinstance(threshold, int | float) and not isinstance(threshold, bool) and abs(threshold) <= MAX_THRESHOLD
    known = isinstance(metric, str) and metric in m.METRICS and isinstance(operator, str) and operator in m.OPERATORS
    if known and number:
        return f"조건({metric} {operator} {threshold})"
    return "조건"


def _failed_calls(trace: Trace) -> list[ExecutedCall]:
    """남은 도구 오류 호출. 예비 경로가 대신한 호출은 뺀다."""
    last = trace.attempts[-1] if trace.attempts else None
    if last is not None and last.tool_errors:
        return [item for _, item in last.tool_errors]
    if not trace.fallback_planned:
        return []
    left = {r.failed_index for r in trace.replacements if not r.replaced}
    earlier = next((a.tool_errors for a in reversed(trace.attempts[:-1]) if a.tool_errors), ())
    return [item for index, item in earlier if index in left]
