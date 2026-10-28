"""`get_monthly_series` — 항목의 월별 값 전부와 최고·최저 월. 실행 함수는 도구 구현 task에서 붙인다."""

from __future__ import annotations

from .. import metrics as m
from ..declaration import AGGREGATION, FACILITY_IDS, PERIOD, PERIOD_REQUIRED, Tool, ToolSpec, enum, frozen

SPEC = ToolSpec(
    name="get_monthly_series",
    description=(
        "항목의 월별 값 전부(개수를 자르지 않음)와 최고·최저 월을 구한다. "
        "발전량·추정정산액은 월 합계, 이용률은 월 평균이다."
    ),
    properties=frozen(
        {
            "metric": enum(m.names(m.OUTPUT_METRICS), "월별로 볼 항목"),
            **PERIOD,
            "facility_ids": FACILITY_IDS,
            "aggregation": {**AGGREGATION, "description": "기상·SMP의 월 집계 방법(설비 항목은 고정)"},
        }
    ),
    required=("metric", *PERIOD_REQUIRED),
)
TOOL = Tool(SPEC)
