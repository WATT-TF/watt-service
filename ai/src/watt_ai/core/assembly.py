"""답 조립: 실행한 호출들의 `ToolResult` → 06 `figures`·`evidence`·`status`·`data_caveats`.

숫자를 만들지 않는다. figures 값은 도구 `values`·`usage.day_counts`와 `derived`·`contribution`(data 순수 함수)에서만 온다.

규칙(수치 매칭 정책 v0.5, 검토 M2·M3):
- evidence는 호출 순서대로 이어 붙이고, figure의 `source_ref` = 앞 호출 evidence 수 + 그 도구 안 evidence 인덱스.
  도구 안 인덱스는 값 행·일수 행의 `evidence`를 쓴다. 값 행에 없으면 0번(도구의 주 근거 줄 — 정산액이면 01 발전량 줄).
- figure 설비·기간: 값 행에 있으면 그대로. 없으면 기간은 호출의 계산 기간(`usage.start/end`), 설비는 계산에 쓴 설비가
  하나일 때만 그 설비. 여러 설비 합계는 null(`ALL`은 8기 전체로 읽힐 수 있어 쓰지 않는다).
- 값 figure·파생 figure는 (값·단위·설비·기간)이 같은 줄을 처음 것만 남긴다(설비 하나 조회의 기간 합계 = 설비 순위 1위 줄).
  일수 figure는 지우지 않는다. 같은 호출의 `candidate`·`matched`처럼 값·기간이 같아도 뜻이 다르다(v0.5: judged·matched는 반드시).
- `diagnostics`는 figures에 넣지 않는다. `usage.day_counts`가 있으면 일수는 거기서만 쓰고 단위 `일` 값 행은 뺀다.
- 일수 0은 그대로 넣는다. 0이면 빼도 되는 일수는 `DROPPABLE_ZERO_DAYS`(unknown·outside_span)뿐이다.
- status·caveat는 판정기(`watt_data.query.judgement`) 결과를 그대로 쓴다. status가 refused면 figures를 비운다.
- 기여 분석(DEC-20261031-01 결정 6)이 발동하면 figure를 파생 figure 뒤에 붙이고 결과를 `contribution`에 남긴다.
  기여 figure는 지우지 않는다. 설비·기간이 null이라 키가 사실상 (값·단위)뿐이어서, 한 달 기간(비 3개가 모두 1)이나
  두 몫이 50·50일 때 뜻이 다른 figure가 빠진다. 도구 figure는 기간이 있어 겹치지 않는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from watt_data.query.common import ToolResult, ValueRow
from watt_data.query.contribution import Contribution
from watt_data.query.frames import Frames
from watt_data.query.judgement import Judgement
from watt_data.query.records import DayCount

from .contribution import contribution_figures
from .derived import derived_figures
from .execution import ExecutedCall
from .figures import Figure

DROPPABLE_ZERO_DAYS = frozenset({"unknown", "outside_span"})
DAY_UNIT = "일"


@dataclass(frozen=True)
class Assembled:
    status: str
    figures: tuple[dict[str, Any], ...]
    evidence: tuple[dict[str, Any], ...]
    caveats: tuple[str, ...]
    contribution: Contribution | None = None  # 기여 분석이 발동했을 때만(reason·capacity_changed는 요약·status 재료)


def assemble(executed: Sequence[ExecutedCall], judgement: Judgement, frames: Frames) -> Assembled:
    """도구 오류가 남은 호출 목록은 받지 않는다(판정 status가 None이면 조립하지 않는다).

    `frames`는 파생 수치가 호출의 데이터 기간을 볼 때 쓴다(`compare.derivable`).
    """
    if judgement.status is None:
        raise ValueError("판정 status가 없다(도구 오류가 남았거나 호출이 없다) — 재계획 또는 실패로 처리한다")
    results = [item.result for item in executed]
    if not all(isinstance(r, ToolResult) for r in results):
        raise ValueError("도구 오류가 남은 호출은 조립하지 않는다")
    tool_results = [r for r in results if isinstance(r, ToolResult)]
    offsets = _offsets(tool_results)
    seen: set[tuple[float, str, str | None, date | None, date | None]] = set()
    figures: list[Figure] = []
    for index, result in enumerate(tool_results):
        figures += _first_seen(_value_figures(result, offsets[index]), seen)
        figures += _count_figures(result, offsets[index])
    figures += _first_seen(derived_figures(executed, offsets, frames), seen)
    analysis_figures, analysis = contribution_figures(executed, offsets, frames)
    figures += analysis_figures
    evidence = tuple(e.to_dict() for r in tool_results for e in r.evidence)
    # 기여를 다 나누지 못하면 answered를 partial로 낮추기만 한다(DEC-20261031-01 결정 6)
    status = "partial" if analysis and analysis.reason and judgement.status == "answered" else judgement.status
    if status == "refused":  # 거부 답은 수치를 내지 않는다(06 일관성). 데이터 없는 순위의 일수 0·조건 일수가 남지 않게
        figures = []
    return Assembled(status, tuple(f.to_dict() for f in figures), evidence, judgement.caveats, analysis)


def call_figures(result: ToolResult, offset: int) -> list[Figure]:
    """한 호출의 figures 후보(값 figure 다음 일수 figure). `offset` = 이 호출 앞 호출들의 evidence 수."""
    return _value_figures(result, offset) + _count_figures(result, offset)


def _value_figures(result: ToolResult, offset: int) -> list[Figure]:
    counts = result.usage.day_counts
    rows = [r for r in result.values if r.value is not None and not (counts and r.unit == DAY_UNIT)]
    return [_value_figure(result, row, offset) for row in rows]


def _count_figures(result: ToolResult, offset: int) -> list[Figure]:
    return [_count_figure(result, count, offset) for count in result.usage.day_counts if _keep_count(count)]


def _value_figure(result: ToolResult, row: ValueRow, offset: int) -> Figure:
    local = getattr(row, "evidence", None)  # data v0.5: 값 행의 도구 안 근거 인덱스(없으면 주 근거 0번)
    usage = result.usage
    start, end = (row.period_start, row.period_end) if row.period_start else (usage.start, usage.end)
    return Figure(
        row.label,
        float(row.value),  # type: ignore[arg-type]  # None은 위에서 걸렀다
        row.unit,
        row.formula,
        row.facility_id or _single_facility(result),
        start,
        end,
        offset + _local_ref(result, local),
    )


def _count_figure(result: ToolResult, count: DayCount, offset: int) -> Figure:
    """일수는 날짜를 센 값이라 설비를 붙이지 않는다. 기간은 호출의 계산 기간."""
    usage = result.usage
    ref = offset + _local_ref(result, count.evidence)
    return Figure(count.label, float(count.value), count.unit, count.formula, None, usage.start, usage.end, ref)


def _keep_count(count: DayCount) -> bool:
    return not (count.key in DROPPABLE_ZERO_DAYS and count.value == 0)


def _single_facility(result: ToolResult) -> str | None:
    """설비 도구(`members` 있음)에서 계산에 쓴 설비가 하나일 때만 채운다."""
    used = result.usage.used_facilities or ()
    return used[0] if result.members is not None and len(used) == 1 else None


def _local_ref(result: ToolResult, local: int | None) -> int:
    index = 0 if local is None else local
    if not 0 <= index < len(result.evidence):
        raise ValueError(f"{result.tool}: 근거 인덱스 {index}가 evidence {len(result.evidence)}줄 밖이다")
    return index


def _offsets(results: Sequence[ToolResult]) -> list[int]:
    offsets, total = [], 0
    for result in results:
        offsets.append(total)
        total += len(result.evidence)
    return offsets


def _first_seen(
    figures: Sequence[Figure], seen: set[tuple[float, str, str | None, date | None, date | None]]
) -> list[Figure]:
    """`seen`에 없는 figure만 남기고 `seen`에 더한다(값 figure·파생 figure 공용, 일수 figure는 거치지 않는다)."""
    kept = []
    for figure in figures:
        key = figure.identity
        if key not in seen:
            seen.add(key)
            kept.append(figure)
    return kept
