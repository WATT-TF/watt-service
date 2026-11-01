"""도구 공통 반환 `ToolResult`, 입력 오류 `ToolError`, 비교용 순수 함수.

형식은 확정 스키마 0절 "공통 반환 `ToolResult`"를 따른다. 값은 반올림하지 않고, 단위는 06 단위만 쓴다.
caveat·status는 여기서 판정하지 않는다. 도구는 판정 재료(`usage`·`coverage`)만 내고, caveat는 `caveats.py`가 정한다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from watt_contracts import SOURCE_FILES, UNITS

from .records import DayCount, FacilityRecord, Refusal

Coverage = Literal["full", "partial", "none"]
COVERAGES: tuple[str, ...] = ("full", "partial", "none")

# 입력 오류 코드. 값을 추정해 고치지 않고 이 객체를 돌려 LLM 재계획으로 넘긴다(DEC-20261027-03).
ERROR_CODES: tuple[str, ...] = (
    "unknown_tool",
    "bad_arguments",
    "bad_date",
    "reversed_period",
    "unknown_facility",
    "not_implemented",
)
EXCLUDE_REASONS: tuple[str, ...] = ("no_data_in_period",)
# 원본 대 보정 진단 결과(`get_generation` value_basis=원본). None = 진단을 요청하지 않음
#   ok: 배율 계산함 · not_applicable: 범위에 보정 행이 없음 · raw_missing: 보정 행의 원본 값이 빔
#   zero_denominator: 보정 행의 보정값 합이 0이라 배율을 정의할 수 없음
RAW_CHECKS: tuple[str, ...] = ("ok", "not_applicable", "raw_missing", "zero_denominator")
# 계산에서 뺀 날의 사유. 값을 0으로 채우지 않고 빼서 그 일수를 남긴다(도구를 추가할 때 사유를 더한다)
#   smp_missing: 그날 SMP 값이 없어 정산 계산에서 뺌
#   metric_missing: 그날 행은 있지만 그 항목 값이 비어 있어 뺌(일사·일조 결측 등)
#   no_row: 요청 기간의 그날에 행 자체가 없어 뺌(예: 제공 기상 기간 밖)
#   irradiance_missing·irradiance_zero: 효율 계산에서 그날 일사가 없거나 영이라 분모를 만들 수 없음
#   generation_missing: 대상 설비 행이 하나도 없는 날(발전량·정산·kwh_per_mj·kwh_per_kw_mj 공통, DEC-04 보완 8)
#   capacity_missing: kwh_per_kw_mj 계산에서 그날 설비용량 값이 빠진 설비가 있음(kwh_per_mj는 용량을 쓰지 않음)
#   condition_missing: 조건 항목(기상·SMP) 값이 없어 조건을 판단할 수 없는 날(행이 없거나 값이 빔)
# 설비 도구에서 `metric_missing`은 그 지표 값이 빈 설비-일 수다(예: 이용률). 기상·SMP에서는 날짜 수다
EXCLUDED_DAY_REASONS: tuple[str, ...] = (
    "smp_missing",
    "metric_missing",
    "no_row",
    "irradiance_missing",
    "irradiance_zero",
    "generation_missing",
    "capacity_missing",
    "condition_missing",
)


@dataclass(frozen=True)
class ToolError:
    """도구가 계산하지 않고 돌려주는 입력 오류. `valid`는 고를 수 있는 값(있을 때만)."""

    code: str
    message: str
    field: str | None = None
    valid: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.code not in ERROR_CODES:
            raise ValueError(f"알 수 없는 오류 코드: {self.code}")

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"error": self.code, "message": self.message}
        if self.field:
            result["field"] = self.field
        if self.valid:
            result["valid"] = list(self.valid)
        return result


@dataclass(frozen=True)
class ValueRow:
    """값 하나. `value`는 반올림하지 않은 값이고 None은 계산할 수 없음(0으로 대신하지 않음).
    `evidence`: 이 값이 기대는 그 호출 evidence 줄 인덱스(답 조립이 `source_ref`로 다시 매긴다). `missing_facilities`:
    하루를 나타내는 행에서 그날 데이터 기간 안인데 01 행 자체가 없는 설비(요약 문장용, figures·06 필드 아님)."""

    label: str
    value: float | None
    unit: str
    formula: str
    facility_id: str | None = None
    period_start: date | None = None
    period_end: date | None = None
    rank: int | None = None
    observed_days: int | None = None
    evidence: int = 0
    missing_facilities: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.unit not in UNITS:
            raise ValueError(f"06 단위 enum에 없는 단위: {self.unit!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "facility_id": self.facility_id,
            "period_start": _iso(self.period_start),
            "period_end": _iso(self.period_end),
            "value": self.value,
            "unit": self.unit,
            "formula": self.formula,
            "rank": self.rank,
            "observed_days": self.observed_days,
            "evidence": self.evidence,
            "missing_facilities": list(self.missing_facilities),
        }


@dataclass(frozen=True)
class Excluded:
    facility_id: str
    reason: str

    def __post_init__(self) -> None:
        if self.reason not in EXCLUDE_REASONS:
            raise ValueError(f"알 수 없는 제외 사유: {self.reason}")


@dataclass(frozen=True)
class Members:
    """계산에 넣은 설비와 뺀 설비(사유 포함). 그룹 소속은 00 마스터가 정하고 조용히 빼지 않는다(쟁점 H)."""

    included: tuple[str, ...]
    excluded: tuple[Excluded, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "included": list(self.included),
            "excluded": [{"facility_id": e.facility_id, "reason": e.reason} for e in self.excluded],
        }


@dataclass(frozen=True)
class Evidence:
    """읽은 파일·조건·열·행 수. `row_count` = 이 `filter`가 선택하는 원천 행 수(조건부 근거 합의 2026-10-29).

    `filter`에는 선택 기준(설비·기간·조건 만족일)만 적고, 읽은 뒤 뺀 행은 `usage.excluded_days`로 알린다(값이 빈 행도
    선택된 행이라 센다). 찾은 행이 없으면 0인 줄도 남긴다.
    """

    source_file: str
    filter: str
    columns: tuple[str, ...]
    row_count: int

    def __post_init__(self) -> None:
        if self.source_file not in SOURCE_FILES:
            raise ValueError(f"06 근거 파일 enum에 없는 파일: {self.source_file!r}")
        if self.row_count < 0:
            raise ValueError("row_count는 0 이상이어야 한다")

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_file": self.source_file,
            "filter": self.filter,
            "columns": list(self.columns),
            "row_count": self.row_count,
        }


@dataclass(frozen=True)
class ExcludedDays:
    """계산에서 뺀 날짜 수와 사유."""

    reason: str
    days: int

    def __post_init__(self) -> None:
        if self.reason not in EXCLUDED_DAY_REASONS:
            raise ValueError(f"알 수 없는 제외 사유: {self.reason}")
        if self.days <= 0:
            raise ValueError("뺀 날이 없으면 ExcludedDays를 만들지 않는다")


@dataclass(frozen=True)
class Usage:
    """caveat 판정 재료. `clipped`: 요청 기간이 지원 범위와 일부만 겹쳐 잘렸는지.

    `used_facilities`: 최종 반환 수치 계산에 실제 기여한 설비 ID(넣은 설비 순서). 기록된 0도 기여로 보고,
    결측으로 뺀 행의 설비는 넣지 않는다. None = 도구가 아직 기재하지 않음, () = 실제 사용 설비 없음.
    `day_counts`: 날짜별 순위·조건부 집계의 일수(`DayCount`). 없으면 비어 있고 dict에서는 null이다.
    """

    facilities: tuple[str, ...]
    start: date | None
    end: date | None
    metrics: tuple[str, ...]
    weather_requested: bool = False
    irradiance_requested: bool = False
    zero_days: int = 0
    missing_days: int = 0
    unit_corrected_rows: int = 0
    clipped: bool = False
    install_type_used: bool = False
    raw_check: str | None = None
    excluded_days: tuple[ExcludedDays, ...] = ()
    used_facilities: tuple[str, ...] | None = None
    day_counts: tuple[DayCount, ...] = ()

    def __post_init__(self) -> None:
        if self.raw_check is not None and self.raw_check not in RAW_CHECKS:
            raise ValueError(f"알 수 없는 원본 진단 결과: {self.raw_check}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "facilities": list(self.facilities),
            "start": _iso(self.start),
            "end": _iso(self.end),
            "metrics": list(self.metrics),
            "weather_requested": self.weather_requested,
            "irradiance_requested": self.irradiance_requested,
            "zero_days": self.zero_days,
            "missing_days": self.missing_days,
            "unit_corrected_rows": self.unit_corrected_rows,
            "clipped": self.clipped,
            "install_type_used": self.install_type_used,
            "raw_check": self.raw_check,
            "excluded_days": [{"reason": e.reason, "days": e.days} for e in self.excluded_days],
            "used_facilities": None if self.used_facilities is None else list(self.used_facilities),
            "day_counts": {d.key: d.to_dict() for d in self.day_counts} or None,
        }


@dataclass(frozen=True)
class ToolResult:
    """도구 반환.

    - `values`: 답변 수치(figures) 후보.
    - `facilities`: 설비 정보(이름·본부·설치유형·데이터 기간). `list_facilities`만 채운다.
    - `refusal`: 거부 사유와 조회 가능한 기간·지표 대안. `refuse`만 채운다(figures 후보 아님).
    - `diagnostics`: 진단용 값(예: 원본÷보정 배율). **figures 후보가 아니다.** 답 조립은 이 값을 figures에 넣지 않고
      `answer_summary`에도 숫자로 인용하지 않는다(요약은 figures 값만 인용). 출력 허용 여부는 별도 확인 뒤 정한다.
      값이 `values`와 섞이지 않게 필드를 나눴다.
    """

    tool: str
    values: tuple[ValueRow, ...]
    evidence: tuple[Evidence, ...]
    usage: Usage
    coverage: Coverage
    members: Members | None = None
    notes: tuple[str, ...] = field(default=())
    diagnostics: tuple[ValueRow, ...] = field(default=())
    facilities: tuple[FacilityRecord, ...] = field(default=())
    refusal: Refusal | None = None

    def __post_init__(self) -> None:
        if self.coverage not in COVERAGES:
            raise ValueError(f"알 수 없는 coverage: {self.coverage}")
        if self.coverage == "none" and any(v.value is not None for v in (*self.values, *self.diagnostics)):
            raise ValueError("coverage=none인데 값이 있다")
        if any(not 0 <= v.evidence < len(self.evidence) for v in (*self.values, *self.diagnostics)):
            raise ValueError("값 행의 evidence 인덱스가 근거 줄 범위 밖이다")

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "values": [v.to_dict() for v in self.values],
            "members": self.members.to_dict() if self.members else None,
            "evidence": [e.to_dict() for e in self.evidence],
            "usage": self.usage.to_dict(),
            "coverage": self.coverage,
            "notes": list(self.notes),
            "diagnostics": [v.to_dict() for v in self.diagnostics],
            "facilities": [f.to_dict() for f in self.facilities],
            "refusal": self.refusal.to_dict() if self.refusal else None,
        }


def difference(a: float | None, b: float | None) -> float | None:
    """두 값의 차이 절댓값 |b − a|(DEC-20261030-01). 어느 쪽이 큰지는 이름에 적는다(`compare`). 한쪽이 없으면 None."""
    if a is None or b is None:
        return None
    return abs(b - a)


def ratio(a: float | None, b: float | None) -> float | None:
    """비율 b ÷ a, 단위 `배`(DEC-20261030-01: 두 방향 모두 낸다). a가 0이거나 한쪽이 없으면 None(0으로 나누지 않는다)."""
    if a is None or b is None or a == 0:
        return None
    return b / a


def coverage_of(parts: Sequence[Coverage]) -> Coverage:
    """여러 부분(설비·날짜)의 coverage를 합친다. 모두 full이면 full, 모두 none이면 none, 나머지는 partial."""
    if not parts or all(p == "none" for p in parts):
        return "none"
    return "full" if all(p == "full" for p in parts) else "partial"


def _iso(day: date | None) -> str | None:
    return day.isoformat() if day else None
