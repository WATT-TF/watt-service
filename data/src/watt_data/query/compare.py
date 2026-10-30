"""두 호출 결과의 파생 비교(차이·비율) — DEC-20261030-01(M3, 쟁점 F).

계산만 한다. 어떤 두 호출을 짝지을지(같은 종류 호출이 정확히 2개일 때)와 figure 조립은 답 조립이 한다.

- 대표 값(`representative`, 후보 = 설비·순위가 없는 값 행, 일수 행 제외):
  - 기간이 그 호출의 계산 기간 전체인 첫 후보. 발전량·정산 `기간 합계`(뒤의 `일 평균`이 아님), 이용률·효율 `기간 …`,
    SMP `기간 평균`, 기상·조건부의 합계·평균.
  - 그런 후보가 없으면 후보가 하나뿐일 때 그 행. 기상·조건부의 최댓값·최솟값은 행 기간이 그 값이 나온 하루다.
  - 그 밖(여러 달 월별 시계열처럼 후보가 여럿, 순위처럼 후보가 없음)은 None → 파생하지 않는다.
- 차이: 절댓값 |b − a| 하나다(`common.difference`). 어느 쪽이 큰지는 `larger`로 돌려주고 이름에 적는다.
- 비율은 두 방향 b ÷ a, a ÷ b(단위 `배`). 분모가 0인 방향만 뺀다(차이 값은 낸다). 분자 쪽은 `numerator`.
- °C는 비율을 내지 않는다(0이 기준점이 아니다).
- 두 대표 값의 이름·단위가 같아야 한다. 한 달짜리 월별 시계열은 행 이름이 달 이름이라 달이 다르면 비교하지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .common import ToolResult, ValueRow, difference, ratio

RATIO_UNIT = "배"
NO_RATIO_UNITS = frozenset({"°C"})
COUNT_UNIT = "일"

Side = Literal["a", "b"]


@dataclass(frozen=True)
class Derived:
    """파생 값 하나. 차이 값에는 `larger`(큰 쪽, 같으면 `same`), 비율에는 `numerator`(분자 쪽)만 채운다."""

    kind: Literal["difference", "ratio"]
    value: float
    unit: str
    larger: Side | Literal["same"] | None = None
    numerator: Side | None = None


def representative(result: ToolResult) -> ValueRow | None:
    """호출의 대표 값. 없으면 None(그 호출은 파생하지 않는다)."""
    span = (result.usage.start, result.usage.end)
    candidates = [
        row
        for row in result.values
        if row.value is not None and row.facility_id is None and row.rank is None and row.unit != COUNT_UNIT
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
