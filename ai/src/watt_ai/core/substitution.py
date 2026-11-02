"""예비 경로 대체 판정: 도구 오류로 끝난 LLM 호출을 규칙 계획의 성공 호출이 요청 부분 전부 대신하는지 본다.

DEC-20261027-03 "예비 경로 발동 조건"·DEC-20261028-04 보완 2: 성공 호출만으로 `answered`를 내 실패한 요청을 숨기지 않는다.
대신하지 못한 오류 호출은 판정기 입력에 남아 status가 None이 되고 흐름이 차단한다(종료 코드 6). 판정은 순수 함수다.

오류 호출의 "요청 부분" = 그 호출 인자 중 **읽을 수 있는 것**. 오류의 원인인 잘못된 인자는 요청으로 보지 않는다.
규칙 호출 하나가 오류 호출 하나를 대신하려면 아래를 모두 만족한다(규칙 하나 = 함수 하나, `CRITERIA`).

    same_tool       같은 도구다. 다른 도구는 같은 질문을 다른 계산으로 답할 수 있어 대신한다고 보지 않는다 —
                    단 하나, 조건 요약의 조건 지표를 읽을 수 없을 때(조건이 요청 부분이 아니다)는 대상 지표를 기간 도구가 대신할 수 있다
    same_subject    지표·종류·조건 지표 인자(`SUBJECT_KEYS`)가 오류 호출에서 유효한 enum 값이면 같은 값이다.
                    도구가 다르면 두 호출이 조회하는 지표(`_period_subject`)가 같다
    same_aggregation 도구가 다르면 오류 호출의 집계(유효한 enum 값일 때)가 규칙 호출 도구의 집계와 같다
    covers_period   오류 호출의 기간을 읽을 수 있으면 규칙 호출 기간이 그 기간을 포함한다
    covers_facility 오류 호출의 설비를 펼칠 수 있으면 규칙 호출 설비(생략 = 전체)가 그 설비를 모두 포함한다
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from watt_data.query import metrics as m
from watt_data.query import registry
from watt_data.query.common import ToolError
from watt_data.query.selection import FacilityInfo, Period, expand_facilities, parse_period

from .execution import ExecutedCall
from .planning import PlannedCall

SUBJECT_KEYS = ("metric", "target_metric", "kind", "condition_metric")
_ENUMS: dict[tuple[str, str], frozenset[Any]] = {
    (d["function"]["name"], key): frozenset(spec["enum"])
    for d in registry.declarations()
    for key, spec in d["function"]["parameters"].get("properties", {}).items()
    if "enum" in spec
}

GENERATION = next(x.name for x in m.FACILITY_METRICS if x.column == "발전량_kWh")
SETTLEMENT = next(x.name for x in m.FACILITY_METRICS if x.formula)
SMP = m.SMP_METRIC.name
# 기간 조회 도구 → 조회하는 지표. 문자열 = 도구가 그 지표만 다룬다, `metric` 인자 = 그 인자 값이 지표다
_PERIOD_SUBJECT: dict[str, str] = {
    "get_generation": GENERATION,
    "get_settlement": SETTLEMENT,
    "get_smp": SMP,
}
_PERIOD_SUBJECT_ARG = ("get_weather", "get_capacity_factor")
# 집계 인자가 없는 기간 도구가 값을 묶는 방식. get_weather는 `aggregation` 인자를 따른다
_PERIOD_AGGREGATION = {
    "get_generation": "sum",
    "get_settlement": "sum",
    "get_smp": "mean",
    "get_capacity_factor": "mean",
}
# 조건 요약: 조건 지표를 읽을 수 없으면 조건은 요청 부분이 아니라 대상 지표의 기간 조회가 남는다
_CONDITIONAL = "get_conditional_summary"

Criterion = Callable[[PlannedCall, PlannedCall, Sequence[FacilityInfo]], bool]


@dataclass(frozen=True)
class Replacement:
    """오류 호출 하나의 대체 관계. `by`가 비면 대신하지 못했다(판정기 입력에 남는다)."""

    failed_index: int  # 오류가 난 계획 안의 호출 위치
    tool: str
    error_code: str
    by: tuple[int, ...]  # 규칙 계획 안에서 이 호출을 대신한 호출 위치

    @property
    def replaced(self) -> bool:
        return bool(self.by)

    def to_dict(self) -> dict[str, Any]:
        return {
            "failed_index": self.failed_index,
            "tool": self.tool,
            "error_code": self.error_code,
            "by": list(self.by),
        }


def _unconditioned(call: PlannedCall) -> bool:
    """조건 지표를 읽을 수 없는 조건 요약(조건 없이 대상 지표만 남은 요청)."""
    return (
        call.tool == _CONDITIONAL
        and call.args.get("condition_metric") not in _ENUMS[(_CONDITIONAL, "condition_metric")]
    )


def _target(call: PlannedCall) -> str | None:
    value = call.args.get("target_metric")
    return value if value in _ENUMS[(_CONDITIONAL, "target_metric")] else None


def _period_subject(call: PlannedCall) -> str | None:
    if call.tool in _PERIOD_SUBJECT:
        return _PERIOD_SUBJECT[call.tool]
    return call.args.get("metric") if call.tool in _PERIOD_SUBJECT_ARG else None


def same_tool(failed: PlannedCall, rule: PlannedCall, master: Sequence[FacilityInfo]) -> bool:
    return failed.tool == rule.tool or _unconditioned(failed)


def same_subject(failed: PlannedCall, rule: PlannedCall, master: Sequence[FacilityInfo]) -> bool:
    if failed.tool != rule.tool:  # 조건 없는 조건 요약 → 대상 지표를 조회하는 기간 도구
        return _target(failed) is not None and _target(failed) == _period_subject(rule)
    for key in SUBJECT_KEYS:
        value = failed.args.get(key)
        if value in _ENUMS.get((failed.tool, key), frozenset()) and rule.args.get(key) != value:
            return False
    return True


def same_aggregation(failed: PlannedCall, rule: PlannedCall, master: Sequence[FacilityInfo]) -> bool:
    asked = failed.args.get("aggregation")
    if failed.tool == rule.tool or asked not in _ENUMS.get((failed.tool, "aggregation"), frozenset()):
        return True
    return asked == _PERIOD_AGGREGATION.get(rule.tool, rule.args.get("aggregation"))


def covers_period(failed: PlannedCall, rule: PlannedCall, master: Sequence[FacilityInfo]) -> bool:
    asked = _period(failed.args)
    if asked is None:
        return True
    given = _period(rule.args)
    return given is not None and given.start <= asked.start and asked.end <= given.end


def covers_facility(failed: PlannedCall, rule: PlannedCall, master: Sequence[FacilityInfo]) -> bool:
    asked = _expand(failed.args.get("facility_ids"), master)  # 생략 = 전체 설비 요청
    if asked is None:
        return True
    given = _expand(rule.args.get("facility_ids"), master)
    return given is not None and set(asked) <= set(given)


CRITERIA: tuple[Criterion, ...] = (same_tool, same_subject, same_aggregation, covers_period, covers_facility)


def substitute(
    failed: Sequence[tuple[int, ExecutedCall]],
    rules: Sequence[ExecutedCall],
    master: Sequence[FacilityInfo],
    criteria: Sequence[Criterion] = CRITERIA,
) -> tuple[Replacement, ...]:
    """오류 호출(계획 안 위치, 실행 결과)마다 그 호출을 대신한 규칙 호출 위치. 규칙 호출은 성공한 것만 본다."""
    result = []
    for index, item in failed:
        error = item.result
        code = error.code if isinstance(error, ToolError) else ""
        by = tuple(
            i for i, rule in enumerate(rules) if rule.ok and all(c(item.call, rule.call, master) for c in criteria)
        )
        result.append(Replacement(index, item.call.tool, code, by))
    return tuple(result)


def _period(args: Mapping[str, Any]) -> Period | None:
    start, end = args.get("start_date"), args.get("end_date")
    if not isinstance(start, str) or not isinstance(end, str):
        return None
    period = parse_period(start, end)
    return None if isinstance(period, ToolError) else period


def _expand(value: Any, master: Sequence[FacilityInfo]) -> tuple[str, ...] | None:
    selected = expand_facilities(value, master)
    return None if isinstance(selected, ToolError) else selected.facility_ids
