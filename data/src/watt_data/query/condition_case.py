"""조건 호출(D09·D11의 `condition_metric`)의 조건 쪽 판정 경우 — 조건부 근거 합의 v0.5 2절(주최 측 회신 2026-10-29).

판정 순서는 대상 쪽이 먼저다. 대상 쪽에 유효한 범위가 없으면(A1~A4) 이 모듈은 None을 돌려주고 판정기는 지금 규칙을
그대로 쓴다(조건 만족 0일이라는 이유로 answered로 바꾸지 않는다). 유효한 범위가 있으면 `usage.day_counts`의 값만 읽어
B행 하나를 고른다. 적용 순서는 B5·B6 → B3 → B4 → B2 → B7 → B1이고 판별 칸끼리 겹치지 않는다.

| 경우 | 판별 | 판정기 효과 |
|---|---|---|
| B5 | judged = 0, outside_span > 0 (조건 전체가 기간 규칙 결측) | 값이 없어도 partial, 사유 `condition_not_available` |
| B6 | judged = 0, outside_span = 0 [팀 정책] | 지금 규칙(결과 없음 → refused) |
| B3 | judged > 0, matched = 0 (확인한 날 중 만족한 날 없음) | 결과 있음(answered, 대상 쪽 사유가 있으면 partial) |
| B4 | matched > 0, candidate = 0 (만족일은 있으나 대상 값 없음) | 지금 규칙(refused) |
| B2 | 정상 집계 + outside_span > 0 | 조건 지표의 기간 규칙은 사유가 아니다(한계 코드·일수로만 알림) |
| B7 | 정상 집계 + 기간 중간 결측만 | 지금 규칙(answered) |
| B1 | 정상 집계 | 지금 규칙(answered) |

조건 지표 기간 규칙 예외는 조건 지표에만 적용한다. 대상 지표의 `metric_not_available`, 조건 없는 호출은 그대로다.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from . import metrics as m
from .availability import supported_span
from .common import ToolResult
from .frames import Frames
from .selection import Period

Case = Literal["B1", "B2", "B3", "B4", "B5", "B6", "B7"]


def condition_case(args: Mapping[str, Any], result: ToolResult, frames: Frames, window: Period | None) -> Case | None:
    """조건 호출이고 대상 쪽에 유효한 범위가 있으면 B행, 아니면 None."""
    counts = {d.key: d.value for d in result.usage.day_counts}
    if "condition_metric" not in args or "judged" not in counts:
        return None
    if not target_valid(result, frames, window):
        return None
    if counts["judged"] == 0:
        return "B5" if counts.get("outside_span", 0) > 0 else "B6"
    if counts["matched"] == 0:
        return "B3"
    if counts["candidate"] == 0:
        return "B4"
    if counts.get("outside_span", 0) > 0:
        return "B2"
    return "B7" if counts.get("unknown", 0) > 0 else "B1"


def target_valid(result: ToolResult, frames: Frames, window: Period | None) -> bool:
    """대상 쪽에 유효한 범위가 있다: 요청 기간이 지원 기간과 겹치고, 대상 지표 제공 기간과 겹치고,
    설비 지표면 그 기간에 데이터 기간 안의 대상 설비가 하나 이상 있다(`members.included`)."""
    if window is None or not result.usage.metrics:
        return False
    target = m.METRICS.get(result.usage.metrics[0])
    if target is None:
        return False
    span = supported_span(frames, target.name)
    if span is None or window.end < span[0] or window.start > span[1]:
        return False
    return not target.per_facility or bool(result.members and result.members.included)
