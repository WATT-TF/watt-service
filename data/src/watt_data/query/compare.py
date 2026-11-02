"""두 호출 결과의 파생 비교(차이·비율) — DEC-20261030-01(M3, 쟁점 F).

값 계산과 "파생에 쓸 수 있는 호출인가"만 정한다. 어떤 두 호출을 짝지을지(같은 종류 호출이 정확히 2개일 때)와
figure 조립은 답 조립이 한다.

- 파생에 쓰는 두 호출(`pair_derivable`, 답 조립은 이 함수 하나로 판정한다):
  - 호출마다(`derivable`) 기상(`get_weather`) 호출이 아니고(결정 8), 실제 계산 기간이 요청 기간보다 짧지 않다
    (`shortened`, 결정 9). 기상 호출의 값 행은 그대로 figure가 되고 차이·비율만 내지 않는다.
  - 짝으로는 요청 설비가 같은데 넣은 설비가 다르지 않다(`member_mismatch`, 결정 10).
- 대표 값(`representative`, 후보 = 설비·순위가 없는 값 행, 일수 행 제외):
  - "설비 없음"은 조립 전 도구 결과(`ValueRow.facility_id`) 기준이다. 답 조립이 설비 하나 조회의 figure에 설비를
    채우는 것(M2)과 다르다.
  - 기간이 그 호출의 계산 기간 전체인 첫 후보. 발전량·정산 `기간 합계`(뒤의 `일 평균`이 아님), 이용률·효율 `기간 …`,
    SMP `기간 평균`, 기상·조건부의 합계·평균. "첫"은 도구 출력 순서를 따른다(순서는 테스트로 고정한다).
  - 그런 후보가 없으면 후보가 하나뿐일 때 그 행. 기상·조건부의 최댓값·최솟값은 행 기간이 그 값이 나온 하루다.
  - 그 밖(여러 달 월별 시계열처럼 후보가 여럿, 순위처럼 후보가 없음)은 None → 파생하지 않는다.
- 차이: 절댓값 |b − a| 하나다(`common.difference`). 어느 쪽이 큰지는 `larger`로 돌려주고 이름에 적는다.
- 비율은 두 방향 b ÷ a, a ÷ b(단위 `배`). 분모가 0인 방향만 뺀다(차이 값은 낸다). 분자 쪽은 `numerator`.
- °C는 비율을 내지 않는다(0이 기준점이 아니다).
- 두 대표 값의 이름·단위가 같아야 한다. 한 달짜리 월별 시계열은 행 이름이 달 이름이라 달이 다르면 비교하지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from . import metrics as m
from .availability import supported_span
from .common import Members, ToolResult, ValueRow, difference, ratio
from .frames import Frames
from .selection import Period, overlap
from .tools.monthly import PERIOD_LABELS
from .tools.monthly import SPEC as MONTHLY_SPEC

NOT_DERIVED_TOOLS = frozenset({"get_weather"})  # 결정 8
RATIO_UNIT = "배"
NO_RATIO_UNITS = frozenset({"°C"})
COUNT_UNIT = "일"

Side = Literal["a", "b"]

MONTHLY_TOOL = MONTHLY_SPEC.name
MONTHLY_PERIOD_LABELS = tuple(PERIOD_LABELS.values())


@dataclass(frozen=True)
class Derived:
    """파생 값 하나. 차이 값에는 `larger`(큰 쪽, 같으면 `same`), 비율에는 `numerator`(분자 쪽)만 채운다."""

    kind: Literal["difference", "ratio"]
    value: float
    unit: str
    larger: Side | Literal["same"] | None = None
    numerator: Side | None = None


def pair_derivable(a: ToolResult, b: ToolResult, frames: Frames) -> bool:
    """두 호출을 파생에 쓸 수 있는가(결정 8·9·10). 답 조립은 True일 때만 두 대표 값을 비교한다."""
    return derivable(a, frames) and derivable(b, frames) and not member_mismatch(a, b)


def derivable(result: ToolResult, frames: Frames) -> bool:
    """호출 하나를 파생에 쓸 수 있는가(결정 8·9). 짝 조건(결정 10)까지 보려면 `pair_derivable`을 쓴다."""
    return result.tool not in NOT_DERIVED_TOOLS and not shortened(result, frames)


def member_mismatch(a: ToolResult, b: ToolResult) -> bool:
    """요청 설비(넣은 설비 + 뺀 설비)는 같은데 넣은 설비가 다르다(결정 10).

    그룹·설비 목록은 코드가 펼치므로 그 기간에 데이터가 없는 설비가 한쪽에서만 빠질 수 있다. 예: 보령 6기 2025-05는
    BR-PV06·07을 빼고 4기 합계, 2026-05는 6기 합계다. 그 비율은 설비 구성 차이로 생긴 값이라 내지 않는다.
    해당하지 않음: 설비를 다르게 고른 비교(요청 설비가 다름), 양쪽에서 같은 설비가 빠진 비교(넣은 설비가 같음),
    설비를 받지 않는 도구(`members` 없음).
    """
    if a.members is None or b.members is None:
        return False
    return _requested(a.members) == _requested(b.members) and set(a.members.included) != set(b.members.included)


def _requested(members: Members) -> set[str]:
    return set(members.included) | {e.facility_id for e in members.excluded}


def shortened(result: ToolResult, frames: Frames) -> bool:
    """실제 계산 기간이 요청 기간보다 짧은가(결정 9). 시작 쪽·끝 쪽을 모두 본다.

    짧다 = 다음 중 하나라도 맞음.
    - 요청 기간이 지원 범위(2023-11-01~2026-08-31)로 잘렸다(`usage.clipped`).
    - 계산에 넣은 설비(`members.included`) 중 데이터 기간이 계산 기간 전체를 덮지 않는 설비가 있다(BR-PV06·07은 2026-04-01부터).
    - 호출 지표(`usage.metrics`, 조건 지표 포함)의 제공 기간이 계산 기간 전체를 덮지 않는다(일사 2024-03-07~, 기상 ~2025-12-31).

    잘림이 아닌 것: 기간 중간의 결측일(`excluded_days`·caveat가 알린다), 달 길이 차이(6월 30일·7월 31일),
    기간 전체에 데이터가 없어 뺀 설비(`members.excluded`, 계산 기간이 아니라 설비 구성의 차이라 결정 10이 짝으로 본다).
    """
    usage = result.usage
    if usage.clipped:
        return True
    if usage.start is None or usage.end is None:
        return False
    window = Period(usage.start, usage.end)
    spans = frames.facility_periods
    included = result.members.included if result.members else ()
    if any(_short(spans.get(facility_id), window) for facility_id in included):
        return True
    return any(_short(supported_span(frames, name), window) for name in usage.metrics if name in m.METRICS)


def _short(span: tuple[date, date] | None, window: Period) -> bool:
    return span is None or overlap(span[0], span[1], window) != "full"


def representative(result: ToolResult) -> ValueRow | None:
    """호출의 대표 값. 없으면 None(그 호출은 파생하지 않는다). 여러 달 월별 시계열은 기간 전체 행이 있어도 대표 값이 없다."""
    span = (result.usage.start, result.usage.end)
    skipped = frozenset(MONTHLY_PERIOD_LABELS) if result.tool == MONTHLY_TOOL else frozenset()
    candidates = [
        row
        for row in result.values
        if row.value is not None
        and row.facility_id is None
        and row.rank is None
        and row.unit != COUNT_UNIT
        and row.label not in skipped
    ]
    for row in candidates:
        if (row.period_start, row.period_end) == span:
            return row
    return candidates[0] if len(candidates) == 1 else None


def compare(a: ValueRow, b: ValueRow) -> tuple[Derived, ...]:
    """a = 계획 순서상 앞 호출의 대표 값, b = 뒤. 이름·단위가 다르거나 값이 없으면 빈 튜플."""
    if a.value is None or b.value is None or (a.label, a.unit) != (b.label, b.unit):
        return ()
    gap = difference(a.value, b.value)
    assert gap is not None  # 두 값이 모두 있다
    larger: Side | Literal["same"] = "same" if a.value == b.value else "b" if b.value > a.value else "a"
    derived = [Derived("difference", gap, a.unit, larger=larger)]
    if a.unit in NO_RATIO_UNITS:
        return tuple(derived)
    directions: tuple[tuple[Side, float, float], ...] = (("b", b.value, a.value), ("a", a.value, b.value))
    for numerator, top, bottom in directions:
        value = ratio(bottom, top)
        if value is not None:
            derived.append(Derived("ratio", value, RATIO_UNIT, numerator=numerator))
    return tuple(derived)
