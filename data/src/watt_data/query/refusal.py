"""`refuse` 도구가 돌려주는 거부 정보와 대안. 다른 모듈을 import 하지 않는다(`common`이 가져다 쓴다).

대안(조회 가능한 기간·지표)은 코드가 데이터 기간과 지표 표에서 만든다. LLM이 지어내지 않는다.
이 값은 답변 수치(figures) 후보가 아니다. 답 조립이 요약 문장의 대안 안내에 쓴다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any


@dataclass(frozen=True)
class Refusal:
    """거부 사유와 대안.

    - `reason`: `item_not_in_data`(데이터에 없는 항목) · `period_out_of_range`(제공 기간 밖).
    - `requested`: 호출에서 받은 요청 요약(로그용, 그대로 돌려준다. 요약 문장에 옮기지 않는다).
    - `period_start`·`period_end`: 조회 가능한 기간(01 발전량 파일의 첫날·마지막 날). 데이터가 없으면 None.
    - `items`: 조회 가능한 출력 지표 이름(지표 표의 출력 지표).
    """

    reason: str
    requested: str | None
    period_start: date | None
    period_end: date | None
    items: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "reason": self.reason,
            "requested": self.requested,
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "period_end": self.period_end.isoformat() if self.period_end else None,
            "items": list(self.items),
        }
