"""`get_settlement` — 기간 추정 정산액(일별 발전량 × 일별 주간평균 SMP의 합). 실행 함수는 도구 구현 task에서 붙인다."""

from __future__ import annotations

from ..declaration import FACILITY_IDS, PERIOD, PERIOD_REQUIRED, Tool, ToolSpec, frozen

SPEC = ToolSpec(
    name="get_settlement",
    description=(
        "기간 추정 정산액(원) 합계를 계산한다. 일별 발전량 × 일별 주간평균 SMP(07~18시)의 합이며 "
        "실제 정산액이 아닌 근사치다."
    ),
    properties=frozen({**PERIOD, "facility_ids": FACILITY_IDS}),
    required=PERIOD_REQUIRED,
)
TOOL = Tool(SPEC)
