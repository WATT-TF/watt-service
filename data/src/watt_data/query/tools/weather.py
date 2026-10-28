"""`get_weather` — 보령 ASOS 기상 항목 1개의 기간 집계(날짜당 1행). 실행 함수는 도구 구현 task에서 붙인다."""

from __future__ import annotations

from .. import metrics as m
from ..declaration import AGGREGATION, PERIOD, PERIOD_REQUIRED, Tool, ToolSpec, enum, frozen

SPEC = ToolSpec(
    name="get_weather",
    description=(
        "보령 ASOS 기상 항목 1개를 기간 집계한다(날짜당 값 1개, 설비 수만큼 중복 합산하지 않음). "
        "max·min이면 그 값의 날짜도 준다. 여러 날짜의 순위는 get_daily_ranking을 쓴다."
    ),
    properties=frozen(
        {"metric": enum(m.names(m.WEATHER_OUTPUT_METRICS), "기상 항목"), "aggregation": AGGREGATION, **PERIOD}
    ),
    required=("metric", "aggregation", *PERIOD_REQUIRED),
)
TOOL = Tool(SPEC)
