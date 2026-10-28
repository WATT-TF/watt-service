"""`refuse` — 데이터에 없는 항목·지원 기간 밖 거부와 조회 가능한 대안. 실행 함수는 도구 구현 task에서 붙인다."""

from __future__ import annotations

from .. import metrics as m
from ..declaration import Tool, ToolSpec, enum, frozen
from ..selection import SUPPORTED_END, SUPPORTED_START

SPEC = ToolSpec(
    name="refuse",
    description=(
        "제공 데이터에 없는 항목(예: 설비 고장, 인버터 효율, REC, 실제 정산)이나 제공 기간"
        f"({SUPPORTED_START}~{SUPPORTED_END}) 밖을 묻는 질문일 때 호출한다. 숫자를 만들지 않고 "
        "조회 가능한 기간·항목을 대안으로 알려 준다. 특정 설비의 데이터가 늦게 시작한 경우는 거부하지 말고 조회 도구를 쓴다."
    ),
    properties=frozen(
        {
            "reason": enum(m.REFUSE_REASONS, "item_not_in_data: 데이터에 없는 항목, period_out_of_range: 제공 기간 밖"),
            "requested": {"type": "string", "description": "요청 내용 요약"},
        }
    ),
    required=("reason",),
)
TOOL = Tool(SPEC)
