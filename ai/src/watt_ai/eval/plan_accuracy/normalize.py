"""인자 비교 정규화와 스키마 유효성. 규칙은 `RULES`에 적고 결과 JSON에 그대로 기록한다.

정규화는 "도구가 같은 계산을 하게 되는 표기 차이"만 없앤다. 기간·설비 해석은 data의 `parse_period`·
`expand_facilities`를 그대로 써서 도구 실행과 같은 기준으로 비교한다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from jsonschema import Draft202012Validator

from watt_data.query.common import ToolError
from watt_data.query.selection import FacilityInfo, expand_facilities, parse_period

from .types import PlannedCall

VERSION = "norm_v1"
RULES = (
    "호출 목록은 순서를 보지 않는다. 같은 호출이 여러 번이면 개수까지 비교한다(다중집합)",
    "선언에 default가 있는 인자는 생략과 기본값을 같게 본다(빠진 인자를 기본값으로 채운 뒤 비교)",
    "start_date·end_date는 data parse_period로 풀어 YYYY-MM-DD로 비교한다(YYYY-MM = 그달 1일·말일)",
    "facility_ids는 순서·중복을 보지 않고 data expand_facilities로 설비 ID 집합으로 펼쳐 비교한다"
    "(ID·설비명·본부·설치유형 표기 차이 무시, 생략·빈 목록 = 전체). 설치유형으로 골랐는지 여부도 같아야 한다",
    "숫자는 값으로 비교한다(15 = 15.0). 문자열은 앞뒤 공백만 지우고 그대로 비교한다(enum 포함)",
    "refuse는 reason만 비교한다. requested(자유 요약)는 비교하지 않는다",
    "펼칠 수 없는 값(알 수 없는 설비·날짜 형식 오류)은 원문 그대로 비교하고, 스키마 유효율에서 따로 센다",
)
_REFUSE = "refuse"


def _declarations_by_name(tools: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    return {t["function"]["name"]: t["function"] for t in tools}


def _freeze(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list | tuple):
        return tuple(_freeze(v) for v in value)
    if isinstance(value, dict):
        return tuple(sorted((k, _freeze(v)) for k, v in value.items()))
    return repr(value)


class Normalizer:
    def __init__(self, tools: Sequence[Mapping[str, Any]], master: Sequence[FacilityInfo]) -> None:
        self._decl = _declarations_by_name(tools)
        self._master = tuple(master)
        self._validators = {name: Draft202012Validator(d["parameters"]) for name, d in self._decl.items()}

    def key(self, call: PlannedCall) -> tuple:
        """비교용 정규형(해시 가능)."""
        decl = self._decl.get(call.name)
        if decl is None:
            return (call.name, _freeze(call.arguments))
        properties = decl["parameters"].get("properties", {})
        args = {k: v["default"] for k, v in properties.items() if "default" in v}
        args.update(call.arguments)
        if call.name == _REFUSE:
            args = {"reason": args.get("reason")}
        if "start_date" in args and "end_date" in args:
            period = parse_period(str(args["start_date"]), str(args["end_date"]))
            if not isinstance(period, ToolError):
                args["start_date"], args["end_date"] = period.start.isoformat(), period.end.isoformat()
        if "facility_ids" in properties:
            items = args.get("facility_ids") or None
            selection = expand_facilities(items, self._master) if items is None or isinstance(items, list) else None
            if selection is None or isinstance(selection, ToolError):
                args["facility_ids"] = ("unresolved", tuple(sorted(_freeze(items or ()))))
            else:
                args["facility_ids"] = ("ids", tuple(sorted(selection.facility_ids)), selection.install_type_used)
        return (call.name, tuple(sorted((k, _freeze(v)) for k, v in args.items())))

    def schema_errors(self, call: PlannedCall) -> list[str]:
        """선언 JSON Schema + 설비 펼침 + 기간 해석. 비면 유효."""
        if call.name not in self._validators:
            return [f"알 수 없는 도구 {call.name}"]
        errors = sorted(e.message for e in self._validators[call.name].iter_errors(call.arguments))
        items = call.arguments.get("facility_ids")
        if isinstance(items, list) and items:
            selection = expand_facilities(items, self._master)
            if isinstance(selection, ToolError):
                errors.append(selection.message)
        start, end = call.arguments.get("start_date"), call.arguments.get("end_date")
        if isinstance(start, str) and isinstance(end, str):
            period = parse_period(start, end)
            if isinstance(period, ToolError):
                errors.append(period.message)
        return errors
