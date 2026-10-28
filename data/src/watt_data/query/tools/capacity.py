"""`get_capacity_factor` — 기간 평균 이용률·설비별 순위, 일사량 대비 효율. 실행 함수는 도구 구현 task에서 붙인다."""

from __future__ import annotations

from .. import metrics as m
from ..declaration import FACILITY_IDS, PERIOD, PERIOD_REQUIRED, Tool, ToolSpec, enum, frozen

SPEC = ToolSpec(
    name="get_capacity_factor",
    description=(
        "기간 평균 이용률(%, 이용률 단순평균)과 설비별 순위를 계산한다. "
        "metric으로 일사량 대비 효율(kwh_per_mj: kWh/MJ, kwh_per_kw_mj: kWh/kW/MJ)을 고를 수 있다."
    ),
    properties=frozen(
        {
            **PERIOD,
            "facility_ids": FACILITY_IDS,
            "metric": enum(m.names(m.CAPACITY_METRICS), "계산할 지표", default=m.CAPACITY_METRICS[0].name),
        }
    ),
    required=PERIOD_REQUIRED,
)
TOOL = Tool(SPEC)
