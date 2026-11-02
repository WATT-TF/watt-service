"""기여 분석 figure — DEC-20261031-01 결정 5·6.

계산과 "기여를 나눌 수 있는가"는 data 순수 함수(`watt_data.query.contribution`)가 한다. 이 모듈은 어떤 세 호출을
넘길지(발동 조건)와 figure 변환만 정한다.

발동 조건(질의 문구와 무관한 일반 규칙, 결정 6). 하나라도 아니면 기여 분석을 하지 않는다:
- `get_monthly_series` 호출 중 `metric`이 추정정산액·발전량·SMP인 호출이 **각각 정확히 1개**다.
- 세 호출의 요청 기간(`start_date`·`end_date`)과 실제 계산 기간(`usage.start~end`)이 같다.
- 정산액·발전량 호출의 설비(펼친 결과 `members`)가 같다.
- SMP 호출의 `aggregation`이 생략 또는 `mean`이다.
M3 파생(`derived`)의 "같은 종류 2개"와 별도 규칙이다(지표가 달라 서로 짝이 되지 않는다).

figure = data가 낸 값 행 그대로(비교에 쓴 값 4개·비 3개·몫 2개). 설비·기간은 null(그 달과 기간 전체에 걸친 값),
`source_ref` = 정산액 호출의 근거 시작 위치 + 행 `evidence`. `reason`·`capacity_changed`는 figure가 아니라
`Contribution` 그대로 돌려준다(status 낮추기·요약 문장 재료).
"""

from __future__ import annotations

from collections.abc import Sequence

from watt_data.query import metrics as m
from watt_data.query.common import ToolResult, ValueRow
from watt_data.query.contribution import Contribution, contribution
from watt_data.query.frames import Frames
from watt_data.query.tools.monthly import SPEC as MONTHLY

from .execution import ExecutedCall
from .figures import Figure

GENERATION, _, SETTLEMENT = m.FACILITY_METRICS
METRICS = (SETTLEMENT.name, GENERATION.name, m.SMP_METRIC.name)
SMP_AGGREGATIONS = (None, "mean")


def contribution_figures(
    executed: Sequence[ExecutedCall], offsets: Sequence[int], frames: Frames
) -> tuple[list[Figure], Contribution | None]:
    """발동하지 않으면 `([], None)`. `offsets` = 호출마다 앞 호출들의 evidence 수(조립과 같은 순서)."""
    picked = _pick(executed)
    if picked is None:
        return [], None
    (index, settlement), generation, smp = picked
    result = contribution(settlement, generation, smp, frames)
    return [_figure(row, offsets[index]) for row in result.values], result


def _pick(executed: Sequence[ExecutedCall]) -> tuple[tuple[int, ToolResult], ToolResult, ToolResult] | None:
    found: dict[str, list[int]] = {name: [] for name in METRICS}
    for index, item in enumerate(executed):
        metric = item.call.args.get("metric")
        if item.call.tool == MONTHLY.name and isinstance(item.result, ToolResult) and metric in found:
            found[metric].append(index)
    if any(len(indexes) != 1 for indexes in found.values()):
        return None
    s, g, p = (found[name][0] for name in METRICS)
    calls = [executed[i] for i in (s, g, p)]
    results = [item.result for item in calls if isinstance(item.result, ToolResult)]
    requested = {(item.call.args.get("start_date"), item.call.args.get("end_date")) for item in calls}
    spans = {(r.usage.start, r.usage.end) for r in results}
    if len(requested) != 1 or len(spans) != 1:
        return None
    settlement, generation, smp = results
    if settlement.members != generation.members:
        return None
    if calls[2].call.args.get("aggregation") not in SMP_AGGREGATIONS:
        return None
    return (s, settlement), generation, smp


def _figure(row: ValueRow, offset: int) -> Figure:
    value = float(row.value)  # type: ignore[arg-type]  # 기여 분석 값 행은 값이 있다
    return Figure(row.label, value, row.unit, row.formula, None, None, None, offset + row.evidence)
