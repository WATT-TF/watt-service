"""날짜별 순위·조건부 집계의 일수(`Usage.day_counts`). 조건부 근거 합의(2026-10-29 확정) 4절.

- `candidate`: 그 호출이 하루 값을 만든 날 수 = `count(distinct 일자)` = 집계 행 `observed_days`. 조건이 있으면 조건 만족일 중에서
  센다. "값 있음" 기준은 하루 값 규칙(`daily_values`)을 따른다.
- `judged`: 조건 값이 있는 날, `matched`: 그중 만족한 날, `unknown`: 교집합 달력일 − `judged`(행 없음 + 값 빔).
- `outside_span`: `unknown` 중 조건 지표 제공 기간 밖인 날(기간 규칙 결측). 제공 기간은 요청 기간과 독립(v0.5).
  조건이 있으면 값이 0이어도 낸다. formula에 제공 기간 경계 날짜를 적는다.
- 불변식: `candidate ≤ matched ≤ judged`, `judged + unknown` = 교집합 달력일, `outside_span ≤ unknown`.
- 키마다 figures 필수 정보(label·value·unit·formula)와 근거 줄 인덱스(`evidence`)를 준다. 근거 줄 순서는
  [대상 근거…, 조건 만족일, 조건 값이 있는 날]이고 `candidate`는 첫 대상 근거를 가리킨다.
"""

from __future__ import annotations

from .condition import Condition, ConditionDays
from .daily_values import DailyValues
from .frames import COL_DATE
from .records import DayCount
from .selection import Period

LABELS = {
    "candidate": "계산한 날 수",
    "judged": "조건 값이 있는 일수",
    "matched": "조건 만족 일수",
    "unknown": "조건 결측 일수",
    "outside_span": "조건 지표 제공 기간 밖 일수",
}


def day_counts(
    window: Period | None, daily: DailyValues, condition: Condition | None, judged: ConditionDays | None
) -> tuple[DayCount, ...]:
    """기간이 지원 범위와 겹치지 않으면 일수를 내지 않는다(빈 값)."""
    if window is None:
        return ()
    where = f" and {condition.expression}" if condition else ""
    candidate = f"count(distinct {COL_DATE}) where 하루 값 있음[{daily.formula}]{where}"
    counts = [DayCount("candidate", LABELS["candidate"], len(daily.values), candidate, 0)]
    if condition is None or judged is None:
        return tuple(counts)
    matched_at, judged_at = len(daily.evidence), len(daily.evidence) + 1  # condition_evidence 두 줄의 위치
    has_value = f"count({COL_DATE}) where {condition.metric.column} 값 있음"
    matched = f"count({COL_DATE}) where {condition.expression}"
    unknown = f"{window.days} − {has_value}"  # 실제 달력일을 숫자로 적는다(행이 없어 row_count가 0이어도 읽히게)
    counts += [
        DayCount("judged", LABELS["judged"], judged.judged, has_value, judged_at),
        DayCount("matched", LABELS["matched"], len(judged.matched), matched, matched_at),
        DayCount("unknown", LABELS["unknown"], judged.missing, unknown, judged_at),
        DayCount(
            "outside_span", LABELS["outside_span"], judged.outside_span, _outside_formula(condition, judged), judged_at
        ),
    ]
    return tuple(counts)


def _outside_formula(condition: Condition, judged: ConditionDays) -> str:
    column = condition.metric.column
    if judged.span is None:
        return f"count({COL_DATE}) where 지원 기간에 {column} 값이 없음"
    return f"count({COL_DATE}) where {COL_DATE} ∉ {judged.span[0]}~{judged.span[1]}({column} 제공 기간)"
