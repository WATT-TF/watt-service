"""`get_smp` — 육지 SMP 기간 평균과 최고·최저일. 실행 함수는 도구 구현 task에서 붙인다."""

from __future__ import annotations

from .. import metrics as m
from ..declaration import PERIOD, PERIOD_REQUIRED, Tool, ToolSpec, enum, frozen

SPEC = ToolSpec(
    name="get_smp",
    description="육지 SMP(원/kWh)의 기간 평균(날짜 단순평균)과 최고·최저일을 구한다. kind로 SMP 종류를 고른다.",
    properties=frozen({"kind": enum(list(m.SMP_KINDS), "주간평균은 07~18시 평균(정산 추정에 쓰는 값)"), **PERIOD}),
    required=("kind", *PERIOD_REQUIRED),
)
TOOL = Tool(SPEC)
