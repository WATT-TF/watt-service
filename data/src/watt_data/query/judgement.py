"""판정기 — 최종 도구 호출 목록을 받아 호출별 충족 여부·불충족 사유·caveat와 전체 status를 정한다.

기준: 판정기 입력·출력 계약 v2.4(2026-11-01, 판정 규칙은 v2.3과 같음), DEC-20261028-04. status 규칙은 이 모듈 한 곳에만 둔다.

- 호출마다 재료(유효 결과·불충족 사유·caveat)를 모두 모은 뒤 판정한다(조기 반환 없음).
- `coverage`는 쓰지 않는다. 지표 제공 기간 안의 날짜 단위 결측과 관측값 기준 극값은 불충족이 아니다.
- 도구 오류가 하나라도 남아 있으면 전체 status를 내지 않는다(None). 재시도 대체는 답 조립 단계 몫이라 여기서 다루지 않는다.
- caveat 조건은 `caveats.py`(규칙 하나 = 함수 하나), 적용 시점(세 묶음)은 `_caveats`가 정한다.
- 조건 호출은 대상 쪽을 먼저 보고, 유효하면 조건 쪽 B행(`condition_case`)을 따른다(조건부 근거 합의 v0.5 2절).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from watt_contracts import CAVEAT_CODES

from . import caveats as cv
from . import metrics as m
from .availability import metric_span, supported_span
from .common import ToolError, ToolResult
from .condition_case import Case, condition_case
from .frames import Frames
from .selection import Period, clip, is_short_history, named_facilities, parse_period

Outcome = Literal["answered", "partial", "unanswered", "tool_error"]
Status = Literal["answered", "partial", "refused"]
Purpose = Literal["series", "extrema_only"]

REFUSE, FACILITIES, MONTHLY, CAPACITY = "refuse", "list_facilities", "get_monthly_series", "get_capacity_factor"
# 정확한 날짜 요청으로 보지 않는 도구(설비 정보·월별 조회는 기간이 하루여도 "그날 값" 요청이 아니다)
NOT_EXACT_DATE = frozenset({FACILITIES, MONTHLY})
OUT_OF_SCOPE_REASONS = frozenset({"item_not_in_data", "period_out_of_range", "period_clipped"})
UTILIZATION = m.FACILITY_METRICS[1].name
PER_CAPACITY = next(x.name for x in m.EFFICIENCY_METRICS if x.unit == "kWh/kW/MJ")
_MONTH_LABEL = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_CODES = frozenset(CAVEAT_CODES)


@dataclass(frozen=True)
class CallRecord:
    """답 조립 단계가 넘기는 최종 호출 하나(재시도로 대체된 호출은 빼고 넘긴다)."""

    tool: str
    args: Mapping[str, Any]  # LLM이 낸 원래 인자(기본값 채우기·기간 자르기 전)
    result: ToolResult | ToolError  # registry.call 반환 그대로
    named_facilities: tuple[str, ...] | None = None  # 직접 지명한 설비 ID. None이면 args에서 구한다
    purpose: Purpose | None = None  # 월별 조회의 요청 목적(원래 질문 기준). None = series
    install_type_shown: bool | None = None  # list_facilities 결과의 설치유형을 답에 제시했는지. None = 제시로 봄
    request_id: str | None = None  # 추적용. 판정에는 쓰지 않는다


@dataclass(frozen=True)
class CallJudgement:
    index: int
    tool: str
    outcome: Outcome
    reasons: tuple[str, ...]  # 불충족 사유(충족이면 빈 값)
    caveats: tuple[str, ...]  # 06 enum 순서
    error_code: str | None = None  # tool_error일 때 ToolError.code

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "tool": self.tool,
            "outcome": self.outcome,
            "reasons": list(self.reasons),
            "caveats": list(self.caveats),
            "error_code": self.error_code,
        }


@dataclass(frozen=True)
class Judgement:
    status: Status | None  # 도구 오류가 남았거나 호출이 없으면 None(최종 출력에 쓸 수 없다)
    caveats: tuple[str, ...]  # 호출별 caveat 합집합, 06 enum 순서
    calls: tuple[CallJudgement, ...]
    tool_errors: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "caveats": list(self.caveats),
            "calls": [c.to_dict() for c in self.calls],
            "tool_errors": self.tool_errors,
        }


def judge(calls: Sequence[CallRecord], frames: Frames) -> Judgement:
    """최종 호출 목록 → 호출별 판정과 전체 status·caveat. 모두 answered → answered, 모두 unanswered → refused."""
    judged = tuple(_judge_call(index, call, frames) for index, call in enumerate(calls))
    errors = sum(1 for j in judged if j.outcome == "tool_error")
    outcomes = {j.outcome for j in judged}
    status: Status | None
    if errors or not judged:
        status = None
    elif outcomes == {"answered"}:
        status = "answered"
    elif outcomes == {"unanswered"}:
        status = "refused"
    else:
        status = "partial"
    return Judgement(status, _ordered(c for j in judged for c in j.caveats), judged, errors)


def _judge_call(index: int, call: CallRecord, frames: Frames) -> CallJudgement:
    result = call.result
    if isinstance(result, ToolError):
        return CallJudgement(index, call.tool, "tool_error", (), (), result.code)
    if result.usage.used_facilities is None:
        raise ValueError(f"{call.tool}: usage.used_facilities가 기재되지 않아 판정할 수 없다")
    period = _requested_period(call.args)
    window = clip(period)[0] if period else None
    named = _named(call, frames)
    metrics = tuple(m.METRICS[name] for name in result.usage.metrics if name in m.METRICS)
    presented = any(v.value is not None for v in result.values)  # 숫자 0도 유효
    info = call.tool == FACILITIES and bool(result.facilities)
    no_record = window is not None and any(x.sparse and metric_span(frames, x, window) for x in metrics)
    case = condition_case(call.args, result, frames, window)
    # 적설은 기상 행이 있으면 "기록 없음"도 유효한 답. 조건 만족 0일(B3)은 "확인한 날 중 없다"가 답이다(주최 측 회신)
    has_result = presented or info or no_record or case == "B3"
    reasons = _reasons(call, result, frames, period, window, named, metrics, has_result, case)
    outcome: Outcome = (
        "partial" if case == "B5" else "unanswered" if not has_result else "partial" if reasons else "answered"
    )
    caveats = _caveats(call, result, frames, window, named, metrics, presented, reasons)
    return CallJudgement(index, call.tool, outcome, reasons, caveats)


def _requested_period(args: Mapping[str, Any]) -> Period | None:
    if "start_date" not in args or "end_date" not in args:
        return None
    period = parse_period(args["start_date"], args["end_date"])
    return None if isinstance(period, ToolError) else period


def _named(call: CallRecord, frames: Frames) -> set[str]:
    """직접 지명한 설비. 주어지면 그대로(나안), 없으면 인자 항목별로 다시 해석한다(가안, 그룹·생략은 제외)."""
    if call.named_facilities is not None:
        return set(call.named_facilities)
    named = named_facilities(call.args.get("facility_ids"), frames.facilities)
    return set() if isinstance(named, ToolError) else set(named)


def _reasons(
    call: CallRecord,
    result: ToolResult,
    frames: Frames,
    period: Period | None,
    window: Period | None,
    named: set[str],
    metrics: tuple[m.Metric, ...],
    has_result: bool,
    case: Case | None = None,
) -> tuple[str, ...]:
    reasons: list[str] = []
    if call.tool == REFUSE and result.refusal:
        reasons.append(result.refusal.reason)
    if period is not None and window is None:
        reasons.append("period_out_of_range")
    elif period is not None and window != period:
        reasons.append("period_clipped")
    excluded = {e.facility_id for e in result.members.excluded} if result.members else set()
    if window is not None and named & excluded:  # 기간이 아예 밖이면 그 기간 사유로 설명된다
        reasons.append("named_facility_no_data")
    # 대상 쪽이 유효한 조건 호출(case 있음)은 대상 지표만 본다. 조건 지표의 기간 규칙은 B5에서만 사유가 된다
    checked = metrics[:1] if case else metrics
    if window is not None and any(_beyond_availability(frames, x, window) for x in checked):
        reasons.append("metric_not_available")
    if case == "B5":
        reasons.append("condition_not_available")
    if call.tool == CAPACITY and not has_result and PER_CAPACITY in {x.name for x in metrics}:
        if any(e.reason == "capacity_missing" for e in result.usage.excluded_days):
            reasons.append("capacity_missing")
    if call.tool == MONTHLY and (call.purpose or "series") == "series" and window is not None:
        if _missing_months(result, frames, metrics, window):
            reasons.append("missing_months")
    exact = period is not None and period.start == period.end and call.tool not in NOT_EXACT_DATE
    if exact and "condition_metric" in call.args:
        # 조건이 있으면 그날이 조건을 만족해 계산 대상이 됐는데 값이 빠졌을 때만 행 누락으로 본다.
        # 조건 불성립·조건 값 결측으로 값이 없는 것은 그날 행이 없다는 뜻이 아니다(DEC-20261028-04 "행이 없음")
        usage = result.usage
        exact = usage.missing_days > 0 or any(e.reason != "condition_missing" for e in usage.excluded_days)
    if exact and window is not None and not has_result and not reasons:
        reasons.append("exact_date_no_row")  # 그날 값이 없는 것 말고 다른 원인이 없을 때
    if not has_result and not reasons:
        reasons.append("no_valid_values")
    return tuple(dict.fromkeys(reasons))


def _caveats(
    call: CallRecord,
    result: ToolResult,
    frames: Frames,
    window: Period | None,
    named: set[str],
    metrics: tuple[m.Metric, ...],
    presented: bool,
    reasons: tuple[str, ...],
) -> tuple[str, ...]:
    """세 묶음: 기간 기준·대상 범위 기준은 값이 없는 호출에도, 값 제시 기준은 값을 낸 호출에만 붙는다."""
    usage, names = result.usage, [x.name for x in metrics]
    codes: set[str] = set()
    # 기간 기준
    if cv.no_irradiance_before_2024_03(usage.irradiance_requested, window):
        codes.add("NO_IRRADIANCE_BEFORE_2024_03")
    if cv.no_weather_2026(usage.weather_requested, window):
        codes.add("NO_WEATHER_2026")
    # 대상·범위 기준
    targets = named | set(usage.used_facilities or ())
    if any(is_short_history(frames.facility_periods.get(f)) for f in targets):
        codes.add("SHORT_HISTORY_FACILITY")
    if OUT_OF_SCOPE_REASONS & set(reasons):
        codes.add("OUT_OF_SCOPE")
    # 값 제시 기준(UNIT_CORRECTED_2025H1은 계산에 쓴 행 기준 — 주최 측 회신 2026-10-29)
    if presented and cv.unit_corrected_2025h1(names, usage.unit_corrected_rows):
        codes.add("UNIT_CORRECTED_2025H1")
    if cv.estimated_settlement(names, presented):
        codes.add("ESTIMATED_SETTLEMENT")
    capacity_value = presented and (UTILIZATION in names or PER_CAPACITY in names or usage.install_type_used)
    type_shown = call.tool == FACILITIES and bool(result.facilities) and call.install_type_shown is not False
    if capacity_value or type_shown:
        codes.add("CAPACITY_FACTOR_SIMPLE")
    zero_missing = presented and cv.generation_zero_or_missing(names, usage.zero_days, usage.missing_days)
    # 값을 하나도 못 냈고 계산 대상 설비·기간에 발전량 누락이 있으면 refused와 함께 붙인다(DEC-04 보완, 조건부 근거 합의 3절)
    all_missing = not presented and cv.generation_zero_or_missing(names, 0, usage.missing_days)
    if zero_missing or all_missing or ("exact_date_no_row" in reasons and cv.uses_generation(names)):
        codes.add("ZERO_OR_MISSING_DAYS")
    return _ordered(codes)


def _beyond_availability(frames: Frames, metric: m.Metric, window: Period) -> bool:
    """요청 기간이 그 지표의 제공 기간(지원 범위 안에서 값이 있는 첫날~마지막 날)을 일부라도 벗어남."""
    span = supported_span(frames, metric.name)
    return span is None or window.start < span[0] or window.end > span[1]


def _missing_months(result: ToolResult, frames: Frames, metrics: tuple[m.Metric, ...], window: Period) -> bool:
    """월별 조회에서 지표 제공 기간 안의 월인데 그 월 행이 없음. 적설은 기록 없는 월도 답한 월이다."""
    if not metrics or metrics[0].sparse:
        return False
    span = supported_span(frames, metrics[0].name)
    if span is None:
        return False
    start, end = max(window.start, span[0]), min(window.end, span[1])
    present = {v.label for v in result.values if v.value is not None and _MONTH_LABEL.match(v.label)}
    return any(month not in present for month in _months(start, end))


def _months(start: date, end: date) -> list[str]:
    months, year, month = [], start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def _ordered(codes: Iterable[str]) -> tuple[str, ...]:
    found = set(codes)
    unknown = found - _CODES
    if unknown:
        raise ValueError(f"06 caveat enum에 없는 코드: {sorted(unknown)}")
    return tuple(code for code in CAVEAT_CODES if code in found)
