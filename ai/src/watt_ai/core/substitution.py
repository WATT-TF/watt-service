"""예비 경로 대체 판정: 도구 오류로 끝난 LLM 호출을 규칙 계획의 성공 호출이 요청 부분 전부 대신하는지 본다.

DEC-20261027-03 "예비 경로 발동 조건"·DEC-20261028-04 보완 2: 성공 호출만으로 `answered`를 내 실패한 요청을 숨기지 않는다.
대신하지 못한 오류 호출은 판정기 입력에 남아 status가 None이 되고 흐름이 차단한다(종료 코드 6). 판정은 순수 함수다.

오류 호출의 "요청 부분" = 그 호출 인자 중 **읽을 수 있는 것**. 오류의 원인인 잘못된 인자는 요청으로 보지 않는다.
규칙 호출 하나가 오류 호출 하나를 대신하려면 아래를 모두 만족한다(규칙 하나 = 함수 하나, `CRITERIA`).

    same_tool       같은 도구다(다른 도구는 같은 질문을 다른 계산으로 답할 수 있어 대신한다고 보지 않는다)
    same_subject    지표·종류·조건 지표 인자(`SUBJECT_KEYS`)가 오류 호출에서 유효한 enum 값이면 같은 값이다
    covers_period   오류 호출의 기간을 읽을 수 있으면 규칙 호출 기간이 그 기간을 포함한다
    covers_facility 오류 호출의 설비를 펼칠 수 있으면 규칙 호출 설비(생략 = 전체)가 그 설비를 모두 포함한다
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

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


def same_tool(failed: PlannedCall, rule: PlannedCall, master: Sequence[FacilityInfo]) -> bool:
    return failed.tool == rule.tool


def same_subject(failed: PlannedCall, rule: PlannedCall, master: Sequence[FacilityInfo]) -> bool:
    for key in SUBJECT_KEYS:
        value = failed.args.get(key)
        if value in _ENUMS.get((failed.tool, key), frozenset()) and rule.args.get(key) != value:
            return False
    return True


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


CRITERIA: tuple[Criterion, ...] = (same_tool, same_subject, covers_period, covers_facility)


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
