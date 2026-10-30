"""06 `figures` 항목 하나. 값은 반올림하지 않는다(반올림은 요약 표시에서만)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any


@dataclass(frozen=True)
class Figure:
    name: str
    value: float
    unit: str
    formula: str
    facility_id: str | None
    period_start: date | None
    period_end: date | None
    source_ref: int

    @property
    def identity(self) -> tuple[float, str, str | None, date | None, date | None]:
        """중복 판단 키(값·단위·설비·기간). 이름·산식이 달라도 같은 수치면 한 줄만 남긴다.

        값은 유효숫자 12자리로 비교한다. 같은 합을 다른 순서로 더해 생기는 부동소수 끝자리 오차를 같은 수치로 본다.
        """
        return (float(f"{self.value:.12g}"), self.unit, self.facility_id, self.period_start, self.period_end)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "value": self.value,
            "unit": self.unit,
            "formula": self.formula,
            "facility_id": self.facility_id,
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "period_end": self.period_end.isoformat() if self.period_end else None,
            "source_ref": self.source_ref,
        }
