"""`refuse` 도구가 돌려주는 거부 정보와 대안. 다른 모듈을 import 하지 않는다(`common`이 가져다 쓴다).

대안(조회 가능한 기간·지표)은 코드가 데이터에서 만든다. LLM이 지어내지 않는다.
이 값은 답변 수치(figures) 후보가 아니다. 답 조립이 요약 문장의 대안 안내에 쓴다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any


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
