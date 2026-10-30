"""날짜별 값(`daily_values`)을 쓰는 도구(순위·조건부 집계)의 항목별 안내 문장.

notes는 숫자를 쓰지 않는다(요약에 옮겨져도 숫자 추적이 끊기지 않게). 일수·기간은 usage에 있다.
뺀 날이 있을 때만 그 사유 문장을 붙인다.
"""

from __future__ import annotations

from .. import metrics as m
from ..condition import ConditionDays
from ..daily_values import DailyValues
from ..date_series import sparse_notes
from .capacity import NOTE_EXCLUDED, NOTE_EXCLUDED_PER_CAPACITY, NOTE_GROUP, NOTE_SIMPLE, NOTE_UTIL_BLANK
from .settlement import NOTE_ESTIMATE, NOTE_SMP_MISSING

GENERATION, UTILIZATION, SETTLEMENT = m.FACILITY_METRICS
EFFICIENCY = frozenset(m.names(m.EFFICIENCY_METRICS))
EFFICIENCY_EXCLUDED = frozenset({"irradiance_missing", "irradiance_zero", "generation_missing", "capacity_missing"})
NOTE_SUM = "여러 설비의 날짜별 값은 설비 합계다"
NOTE_PARTIAL_DAY = "그날 행이 없는 설비가 있는 날은 있는 설비 행만 더해 포함했다(행이 없는 설비는 값 행에 따로 적었다)"
NOTE_NO_ROWS = "대상 설비 행이 하나도 없는 날은 영으로 채우지 않고 계산에서 뺐다"
NOTE_BLANK = "항목 값이 비어 있는 날은 영으로 채우지 않고 계산에서 뺐다"
NOTE_NO_ROW = "제공 자료에 행이 없는 날은 계산에서 뺐다"


def metric_notes(
    metric: m.Metric, daily: DailyValues, facility_count: int, judged: ConditionDays | None
) -> tuple[str, ...]:
    reasons = {e.reason for e in daily.excluded}
    if metric.name in EFFICIENCY:
        per_capacity = metric.name == m.EFFICIENCY_METRICS[1].name
        return (
            *(
                (NOTE_EXCLUDED_PER_CAPACITY if per_capacity else NOTE_EXCLUDED,)
                if reasons & EFFICIENCY_EXCLUDED
                else ()
            ),
            *((NOTE_GROUP,) if facility_count > 1 else ()),
            *((NOTE_PARTIAL_DAY,) if any(daily.missing_facilities.get(day) for day in daily.values) else ()),
        )
    if metric is UTILIZATION:
        return (NOTE_SIMPLE, *((NOTE_UTIL_BLANK,) if "metric_missing" in reasons else ()))
    if metric is GENERATION or metric is SETTLEMENT:
        partial_day = any(daily.missing_facilities.get(day) for day in daily.values)
        return (
            *((NOTE_ESTIMATE,) if metric is SETTLEMENT else ()),
            *((NOTE_SUM,) if facility_count > 1 else ()),
            *((NOTE_PARTIAL_DAY,) if partial_day else ()),
            *((NOTE_NO_ROWS,) if "generation_missing" in reasons else ()),
            *((NOTE_SMP_MISSING,) if "smp_missing" in reasons else ()),
        )
    return (
        *((NOTE_BLANK,) if "metric_missing" in reasons else ()),
        *((NOTE_NO_ROW,) if "no_row" in reasons else ()),
        *_sparse_notes(metric, daily, judged),
    )


def _sparse_notes(metric: m.Metric, daily: DailyValues, judged: ConditionDays | None) -> tuple[str, ...]:
    """적설 안내. 조건이 있으면 "기록 없음"은 조건을 만족한 날에 한정한다(요청 기간 전체로 말하지 않는다)."""
    if judged is None or daily.values:
        return sparse_notes(metric, daily.evidence[0].row_count > 0, empty=not daily.values)
    if metric.sparse and judged.matched:
        return (f"조건을 만족한 날에는 {metric.name} 기록이 없다(빈 날을 영으로 채우지 않았다)",)
    return ()  # 만족한 날이 없거나 조건을 판단하지 못한 날은 조건 안내 문장이 설명한다
