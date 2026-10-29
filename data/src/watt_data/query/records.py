"""도구 하나만 채우는 `ToolResult`의 부가 정보. 다른 모듈을 import 하지 않는다(`common`이 가져다 쓴다).

- `FacilityRecord`: `list_facilities`의 설비 정보. 숫자(용량·일수)는 `values`에 따로 있다.
- `Refusal`·`AvailableItem`: `refuse`의 거부 사유와 대안. 대안(조회 가능한 기간·지표)은 코드가 데이터에서 만들고
  LLM이 지어내지 않는다. 답 조립이 요약 문장의 대안 안내에 쓴다.

둘 다 답변 수치(figures) 후보가 아니다.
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
