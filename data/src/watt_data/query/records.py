"""도구 하나만 채우는 `ToolResult`의 부가 정보. 다른 모듈을 import 하지 않는다(`common`이 가져다 쓴다).

- `FacilityRecord`: `list_facilities`의 설비 정보. 숫자(용량·일수)는 `values`에 따로 있다.
- `Refusal`·`AvailableItem`: `refuse`의 거부 사유와 대안. 대안(조회 가능한 기간·지표)은 코드가 데이터에서 만들고
  LLM이 지어내지 않는다. 답 조립이 요약 문장의 대안 안내에 쓴다.
- `DayCount`: 날짜별 순위·조건부 집계의 일수(`Usage.day_counts`). 이것만 figures 후보다(아래 설명).

`FacilityRecord`·`Refusal`·`AvailableItem`은 답변 수치(figures) 후보가 아니다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any


@dataclass(frozen=True)
class FacilityRecord:
    """설비 하나의 정보(`list_facilities`). 숫자 값(용량·일수)은 `values`에 따로 있다.

    - `install_type`: 00 마스터의 추정 분류. `data_start`·`data_end`: 01에 행이 있는 첫날·마지막 날
    - `short_history`: 데이터 기간이 공통 지원 범위 전체를 덮지 않음(설비 ID가 아니라 데이터 기간으로 판정)
    """

    facility_id: str
    name: str
    headquarters: str
    install_type: str
    data_start: date | None
    data_end: date | None
    short_history: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "facility_id": self.facility_id,
            "name": self.name,
            "headquarters": self.headquarters,
            "install_type": self.install_type,
            "data_start": self.data_start.isoformat() if self.data_start else None,
            "data_end": self.data_end.isoformat() if self.data_end else None,
            "short_history": self.short_history,
        }


@dataclass(frozen=True)
class AvailableItem:
    """조회 가능한 출력 지표 하나와 그 지표에 값이 있는 첫날·마지막 날(데이터 기간 안).

    지표마다 기간이 다르다(예: 기상은 발전량보다 일찍 끝나고, 일사는 늦게 시작한다).
    대안 문장은 지표를 이 기간과 함께 안내해야 데이터에 없는 기간을 조회 가능하다고 말하지 않는다.
    """

    name: str
    start: date
    end: date

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "start": self.start.isoformat(), "end": self.end.isoformat()}


@dataclass(frozen=True)
class Refusal:
    """거부 사유와 대안.

    - `reason`: `item_not_in_data`(데이터에 없는 항목) · `period_out_of_range`(제공 기간 밖).
    - `requested`: 호출에서 받은 요청 요약(로그용, 그대로 돌려준다. 요약 문장에 옮기지 않는다).
    - `period_start`·`period_end`: 제공 데이터 기간(01 발전량 파일의 첫날·마지막 날). 데이터가 없으면 None.
    - `items`: 조회 가능한 출력 지표와 지표별 기간. 데이터 기간 안에 값이 하나도 없는 지표는 넣지 않는다.
    """

    reason: str
    requested: str | None
    period_start: date | None
    period_end: date | None
    items: tuple[AvailableItem, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "reason": self.reason,
            "requested": self.requested,
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "period_end": self.period_end.isoformat() if self.period_end else None,
            "items": [item.to_dict() for item in self.items],
        }


# 일수 키: candidate(하루 값을 만든 날, 조건이 있으면 조건 만족일 중에서) · judged(조건 값이 있는 날)
# · matched(조건을 만족한 날) · unknown(조건 값이 없는 날 = 교집합 달력일 − judged)
# · outside_span(unknown 중 조건 지표 제공 기간 밖인 날 = 기간 규칙 결측. 나머지는 기간 중간 결측)
DAY_COUNT_KEYS: tuple[str, ...] = ("candidate", "judged", "matched", "unknown", "outside_span")


@dataclass(frozen=True)
class DayCount:
    """일수 하나. figures 후보다(조건부 근거 합의 2026-10-29, figures 계약).

    - figures 필수 필드를 함께 준다: `label`(→ name)·`value`·`unit`·`formula`, `evidence`는 그 호출의 evidence 배열 인덱스
      (답 조립이 전체 답변 evidence로 합칠 때 `source_ref`로 다시 매긴다).
    - `day_counts`가 있는 결과에서는 일수를 여기서만 인용하고, 단위가 `일`인 values 행은 figures 후보에서 뺀다.
    - 판정기는 `value`만 읽는다.
    """

    key: str
    label: str
    value: int
    formula: str
    evidence: int
    unit: str = "일"

    def __post_init__(self) -> None:
        if self.key not in DAY_COUNT_KEYS:
            raise ValueError(f"알 수 없는 일수 키: {self.key}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "value": self.value,
            "unit": self.unit,
            "formula": self.formula,
            "evidence": self.evidence,
        }
