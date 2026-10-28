"""`refuse` — 데이터에 없는 항목·지원 기간 밖 거부와 조회 가능한 대안.

숫자를 만들지 않는다. 값·근거 없이 `coverage=none`과 `refusal`(사유·대안)만 돌려준다.
최종 status(`refused`)와 caveat(`OUT_OF_SCOPE`)는 이 도구가 정하지 않고 판정 단계가 정한다.
대안은 코드가 만든다: 기간은 01 발전량 파일의 데이터 기간, 지표는 지표 표의 출력 지표.
`notes`는 숫자를 쓰지 않는다(요약에 옮겨져도 숫자 추적이 끊기지 않게). 기간은 `refusal`에 있다.
"""

from __future__ import annotations

from .. import metrics as m
from ..common import ToolResult, Usage
from ..declaration import Tool, ToolCall, ToolSpec, enum, frozen
from ..frames import Frames
from ..refusal import Refusal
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
NOTES = {
    "item_not_in_data": "요청한 항목은 제공 데이터에 없어 수치를 만들지 않았다",
    "period_out_of_range": "요청한 기간은 제공 데이터 기간 밖이라 수치를 만들지 않았다",
}
if set(NOTES) != set(m.REFUSE_REASONS):
    raise RuntimeError("거부 사유 enum과 안내 문장이 다르다")


def run(call: ToolCall, frames: Frames) -> ToolResult:
    reason = call.args["reason"]
    requested = str(call.args.get("requested") or "").strip() or None
    spans = frames.facility_periods.values()
    refusal = Refusal(
        reason,
        requested,
        min((start for start, _ in spans), default=None),
        max((end for _, end in spans), default=None),
        tuple(m.names(m.OUTPUT_METRICS)),
    )
    # 조회한 것이 없어 근거 행도 없다. 사용한 설비·기간·지표가 없으므로 caveat 재료도 비어 있다
    return ToolResult(SPEC.name, (), (), Usage((), None, None, ()), "none", None, (NOTES[reason],), refusal=refusal)


TOOL = Tool(SPEC, run)
