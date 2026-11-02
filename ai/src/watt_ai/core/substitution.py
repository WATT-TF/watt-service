"""예비 경로 대체 판정: 도구 오류로 끝난 LLM 호출을 규칙 계획의 성공 호출이 요청 부분 전부 대신하는지 본다.

DEC-20261027-03 "예비 경로 발동 조건"·DEC-20261028-04 보완 2: 성공 호출만으로 `answered`를 내 실패한 요청을 숨기지 않는다.
대신하지 못한 오류 호출은 판정기 입력에 남아 status가 None이 되고 흐름이 차단한다(종료 코드 6). 판정은 순수 함수다.

오류 호출의 "요청 부분" = 그 호출 인자 중 **읽을 수 있는 것**. 오류의 원인인 잘못된 인자는 요청으로 보지 않는다.
단 조건 인자는 잘못 적혀도 요청이다(`keeps_condition`). 조건을 뺀 값은 요청의 일부만 대신한다.
규칙 호출 하나가 오류 호출 하나를 대신하려면 아래를 모두 만족한다(규칙 하나 = 함수 하나, `CRITERIA`).

    same_tool       같은 도구다. 다른 도구는 같은 질문을 다른 계산으로 답할 수 있어 대신한다고 보지 않는다 —
                    단 하나, 조건 요약의 조건이 아무 날도 거르지 않을 때(`_vacuous_condition`)만 대상 지표를 기간 도구가 대신할 수 있다.
                    진짜 조건을 잘못 적은 호출은 조건 없는 값으로 대신하지 않는다(D07 계약 2절: 일부만 대신하면 오류 호출을 남긴다)
    same_subject    지표·종류·조건 지표 인자(`SUBJECT_KEYS`)가 오류 호출에서 유효한 enum 값이면 같은 값이다.
                    도구가 다르면 두 호출이 조회하는 지표(`_period_subject`)가 같다
    same_aggregation 도구가 다르면 오류 호출의 집계가 유효한 enum 값이고 규칙 호출 도구의 집계와 같다
    keeps_condition 거르지 않는 조건이 아니면 오류 호출의 조건 인자(`CONDITION_KEYS`) 중 유효한 값은 그대로,
                    잘못 적힌 값은 유효한 값으로 규칙 호출에 있다. 조건을 빼면 대신하지 못한다
    same_period     오류 호출의 기간을 읽을 수 있으면 규칙 호출 기간과 같다. 도구가 다르면 읽을 수 있어야 한다
    same_facility   오류 호출의 설비를 펼칠 수 있으면 규칙 호출 설비(생략 = 전체)와 같다. 도구가 다르면 읽을 수 있어야 한다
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
CONDITION_KEYS = ("condition_metric", "operator", "threshold")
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
# 조건 요약: 조건이 아무 날도 거르지 않으면 대상 지표의 기간 조회만 남는다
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


def _vacuous_condition(call: PlannedCall) -> bool:
    """음수가 없는 대상 지표 자신을 음수 초과·이상으로 거는 조건 요약. 모든 날이 통과해 아무것도 거르지 않는다."""
    args = call.args
    threshold = args.get("threshold")
    return (
        call.tool == _CONDITIONAL
        and args.get("condition_metric") == args.get("target_metric")
        and args.get("target_metric") in m.NON_NEGATIVE_METRICS
        and args.get("operator") in (">", ">=")
        and isinstance(threshold, (int, float))
        and not isinstance(threshold, bool)
        and threshold < 0
    )


def _per_facility(call: PlannedCall) -> bool:
    metric = m.METRICS.get(str(call.args.get("target_metric")))
    return metric is None or metric.per_facility


def _target(call: PlannedCall) -> str | None:
    value = call.args.get("target_metric")
    return value if value in _ENUMS[(_CONDITIONAL, "target_metric")] else None


def _period_subject(call: PlannedCall) -> str | None:
    if call.tool in _PERIOD_SUBJECT:
        return _PERIOD_SUBJECT[call.tool]
    return call.args.get("metric") if call.tool in _PERIOD_SUBJECT_ARG else None


def same_tool(failed: PlannedCall, rule: PlannedCall, master: Sequence[FacilityInfo]) -> bool:
    return failed.tool == rule.tool or _vacuous_condition(failed)


def same_subject(failed: PlannedCall, rule: PlannedCall, master: Sequence[FacilityInfo]) -> bool:
    if failed.tool != rule.tool:  # 거르지 않는 조건의 조건 요약 → 대상 지표를 조회하는 기간 도구
        return _target(failed) is not None and _target(failed) == _period_subject(rule)
    for key in SUBJECT_KEYS:
        value = failed.args.get(key)
        if value in _ENUMS.get((failed.tool, key), frozenset()) and rule.args.get(key) != value:
            return False
    return True


def same_aggregation(failed: PlannedCall, rule: PlannedCall, master: Sequence[FacilityInfo]) -> bool:
    asked = failed.args.get("aggregation")
    if failed.tool == rule.tool:
        return True
    return asked in _ENUMS.get((failed.tool, "aggregation"), frozenset()) and asked == _PERIOD_AGGREGATION.get(
        rule.tool, rule.args.get("aggregation")
    )


def _conditioned(call: PlannedCall) -> bool:
    """사용자 조건이 걸린 호출(거르지 않는 조건은 요청이 아니다)."""
    return any(call.args.get(key) is not None for key in CONDITION_KEYS) and not _vacuous_condition(call)


def _valid_condition_value(call: PlannedCall, key: str) -> bool:
    value = call.args.get(key)
    if key == "threshold":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return value in _ENUMS.get((call.tool, key), frozenset())


def _continues_condition(failed: PlannedCall, rule: PlannedCall) -> bool:
    """유효한 조건 값은 그대로, 잘못 적힌 값은 유효한 값으로 바꾼 호출만 조건을 잇는다."""
    return all(
        rule.args.get(key) == failed.args.get(key)
        if _valid_condition_value(failed, key)
        else _valid_condition_value(rule, key)
        for key in CONDITION_KEYS
    )


def keeps_condition(failed: PlannedCall, rule: PlannedCall, master: Sequence[FacilityInfo]) -> bool:
    return not _conditioned(failed) or _continues_condition(failed, rule)


def same_period(failed: PlannedCall, rule: PlannedCall, master: Sequence[FacilityInfo]) -> bool:
    asked, given = _period(failed.args), _period(rule.args)
    if asked is None:
        return failed.tool == rule.tool
    return given is not None and (asked.start, asked.end) == (given.start, given.end)


def same_facility(failed: PlannedCall, rule: PlannedCall, master: Sequence[FacilityInfo]) -> bool:
    if failed.tool != rule.tool and not _per_facility(failed):
        return True  # SMP·기상은 설비로 나뉘지 않는다
    asked = _expand(failed.args.get("facility_ids"), master)  # 생략 = 전체 설비 요청
    if asked is None:
        return failed.tool == rule.tool
    given = _expand(rule.args.get("facility_ids"), master)
    return given is not None and set(asked) == set(given)


CRITERIA: tuple[Criterion, ...] = (
    same_tool,
    same_subject,
    same_aggregation,
    keeps_condition,
    same_period,
    same_facility,
)


def drops_request(
    previous: Sequence[ExecutedCall], rules: Sequence[PlannedCall], master: Sequence[FacilityInfo]
) -> bool:
    """앞 시도에서 실행한 호출(성공·오류 모두) 중 규칙 계획이 잇지 못하는 것이 있는지.

    집계는 보지 않는다. 오류 호출의 집계는 `substitute`가 이미 본다. 여기서 달라지는 것은 성공한 거르지 않는 조건 요약 →
    기간 도구 하나뿐이고, 그 호출은 사라지지 않고 기간 조회로 이어진다.
    """
    criteria = tuple(c for c in CRITERIA if c is not same_aggregation)
    return any(not any(all(c(item.call, rule, master) for c in criteria) for rule in rules) for item in previous)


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
