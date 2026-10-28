"""`get_conditional_summary` — 기상·SMP 조건 1개를 만족한 날만 골라 대상 항목 집계. 실행 함수는 도구 구현 task에서 붙인다."""

from __future__ import annotations

from .. import metrics as m
from ..declaration import (
    AGGREGATION,
    CONDITION_METRIC,
    FACILITY_IDS,
    OPERATOR,
    PERIOD,
    PERIOD_REQUIRED,
    THRESHOLD,
    Tool,
    ToolSpec,
    enum,
    frozen,
)

SPEC = ToolSpec(
    name="get_conditional_summary",
    description=(
        "기상·SMP 조건 1개를 만족한 날만 골라 대상 항목을 집계한다. "
        "조건 항목 값이 없는 날은 판단할 수 없어 제외하고 그 일수를 알려 준다."
    ),
    properties=frozen(
        {
            "target_metric": enum(m.names(m.OUTPUT_METRICS), "집계할 항목"),
            "aggregation": AGGREGATION,
            "condition_metric": CONDITION_METRIC,
            "operator": OPERATOR,
            "threshold": THRESHOLD,
            **PERIOD,
            "facility_ids": FACILITY_IDS,
        }
    ),
    required=("target_metric", "aggregation", "condition_metric", "operator", "threshold", *PERIOD_REQUIRED),
)
TOOL = Tool(SPEC)
