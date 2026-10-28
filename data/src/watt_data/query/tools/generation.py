"""`get_generation` — 기간 발전량 합계·설비별 합계 순위·일 평균. 실행 함수는 도구 구현 task에서 붙인다."""

from __future__ import annotations

from .. import metrics as m
from ..declaration import FACILITY_IDS, PERIOD, PERIOD_REQUIRED, Tool, ToolSpec, enum, frozen

SPEC = ToolSpec(
    name="get_generation",
    description=(
        "기간 발전량(kWh) 합계, 설비별 합계 순위, 일 평균(날짜별 설비 합의 평균)을 계산한다. "
        "월별 값은 get_monthly_series, 날짜별 순위는 get_daily_ranking을 쓴다."
    ),
    properties=frozen(
        {
            **PERIOD,
            "facility_ids": FACILITY_IDS,
            "value_basis": enum(
                m.VALUE_BASES,
                "보정(기본): 2025-01-01~06-30 단위 보정을 반영한 값. 원본: 보정 전 원본 열과 보정값을 함께 보는 진단용",
                default=m.VALUE_BASES[0],
            ),
        }
    ),
    required=PERIOD_REQUIRED,
)
TOOL = Tool(SPEC)
