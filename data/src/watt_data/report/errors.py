"""보고서 오류 두 종류 — 요청이 잘못된 것과 생성 중 검증에 걸린 것을 나눈다(BE 전달 자료 2-3절).

- `ReportRequestError`: 요청 검증(기간·설비·절). be는 422로 돌려주고 실행 기록을 남기지 않는다.
- `ReportCheckFailed`: data 검증 3단계 실패. be는 422 `report_check_failed`와 `failed` 이벤트(stage·error_code)를 남긴다.
"""

from __future__ import annotations

from typing import Any, Literal

RequestCode = Literal["period_invalid", "period_incomplete", "out_of_range", "facility_invalid", "section_invalid"]
CheckStage = Literal["input_check", "row_check_04", "aggregate_check"]


class ReportRequestError(ValueError):
    def __init__(self, code: RequestCode, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class ReportCheckFailed(RuntimeError):
    def __init__(self, stage: CheckStage, error_code: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__(f"{stage}: {error_code}")
        self.stage = stage
        self.error_code = error_code
        self.detail = detail or {}
