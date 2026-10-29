"""`refuse` — 데이터에 없는 항목·지원 기간 밖 거부와 조회 가능한 대안.

숫자를 만들지 않는다. 값·근거 없이 `coverage=none`과 `refusal`(사유·대안)만 돌려준다.
최종 status(`refused`)와 caveat(`OUT_OF_SCOPE`)는 이 도구가 정하지 않고 판정 단계가 정한다.
대안은 코드가 데이터에서 만든다: 제공 기간은 01 발전량 파일의 데이터 기간, 지표는 지표 표의 출력 지표이고
지표마다 그 기간 안에서 값이 있는 첫날·마지막 날을 붙인다(기상·일사는 발전량과 기간이 다르다).
`notes`는 숫자를 쓰지 않는다(요약에 옮겨져도 숫자 추적이 끊기지 않게). 기간은 `refusal`에 있다.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from .. import metrics as m
from ..common import ToolResult, Usage
from ..csv_io import number
from ..declaration import Tool, ToolCall, ToolSpec, enum, frozen
from ..frames import COL_DATE, Frames, Row
from ..records import AvailableItem, Refusal
from ..selection import SUPPORTED_END, SUPPORTED_START, Period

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
# 열이 없는 계산 지표의 입력 지표. 입력 값이 모두 있는 날만 계산할 수 있다
DERIVED_INPUTS = {"추정정산액": (m.FACILITY_METRICS[0], m.SMP_METRIC)}
_UNMAPPED = [x.name for x in m.OUTPUT_METRICS if x.column is None and x.name not in DERIVED_INPUTS]
if _UNMAPPED:
    raise RuntimeError(f"입력 지표를 정하지 않은 계산 지표: {_UNMAPPED}")


def run(call: ToolCall, frames: Frames) -> ToolResult:
    reason = call.args["reason"]
    requested = str(call.args.get("requested") or "").strip() or None
    spans = frames.facility_periods.values()
    starts, ends = [start for start, _ in spans], [end for _, end in spans]
    window = Period(min(starts), max(ends)) if spans else None
    items = available_items(frames, window) if window else ()
    refusal = Refusal(reason, requested, window.start if window else None, window.end if window else None, items)
    # 조회한 것이 없어 근거 행도 없다. 사용한 설비·기간·지표가 없으므로 caveat 재료도 비어 있다
    return ToolResult(SPEC.name, (), (), Usage((), None, None, ()), "none", None, (NOTES[reason],), refusal=refusal)


def available_items(frames: Frames, window: Period) -> tuple[AvailableItem, ...]:
    """출력 지표마다 `window` 안에서 값이 있는 첫날·마지막 날. 값이 하나도 없는 지표는 뺀다."""
    items = []
    for metric in m.OUTPUT_METRICS:
        inputs = DERIVED_INPUTS.get(metric.name, (metric,))
        days = set.intersection(*(_days(_rows(frames, x.source), x.column, window, x.sparse) for x in inputs))
        if days:
            items.append(AvailableItem(metric.name, min(days), max(days)))
    return tuple(items)


def _rows(frames: Frames, source: str) -> tuple[Row, ...]:
    return {m.GENERATION: frames.generation, m.WEATHER: frames.weather, m.SMP: frames.smp}[source]


def _days(rows: Iterable[Row], column: str | None, window: Period, sparse: bool = False) -> set[date]:
    """`column` 값이 있는(빈 값·NaN 아님) 날짜 중 `window` 안의 것.

    `sparse` 지표(적설)는 빈 날이 "기록 없음"이라 값이 없어도 행이 있으면 조회 가능한 날로 센다.
    """
    days = set()
    for row in rows:
        day = (row.get(COL_DATE) or "").strip()
        value = number(row, column) if column else None
        if day and (sparse or (value is not None and value == value)):
            current = date.fromisoformat(day)
            if window.start <= current <= window.end:
                days.add(current)
    return days


TOOL = Tool(SPEC, run)
