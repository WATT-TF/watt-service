"""일사량 대비 효율(kwh_per_mj·kwh_per_kw_mj) 계산에 쓰는 날짜별 재료. 기간 효율 계산과 효율 순위가 같이 쓴다.

확정 스키마 3절·7절:
- 기간 효율 값은 날짜별 비율의 평균이 아니라 **기간 합계끼리의 비율**이다.
  kwh_per_mj = Σ발전량_kWh ÷ Σ일사합_MJm2, kwh_per_kw_mj = Σ발전량_kWh ÷ Σ(그날 설비용량_kW × 일사합_MJm2)
- 여러 설비면 날짜 단위로 묶는다: 그날 설비 발전량 합 ÷ 그날 일사(일사는 날짜당 한 번만 센다).
- 그날 01 행이 있는 설비만 더한다(주최 측 회신 2026-10-29 ①과 데이터사전 계산 관례 "결측 행은 합계에 0으로 포함,
  행이 없는 날은 보간하지 않는다", DEC-04 보완 8). 발전량이 빈 행은 0으로 넣고, kwh_per_kw_mj 분모의 용량도
  행이 있는 설비의 그날 용량만 더한다. 행이 없는 설비는 그날의 `missing`에 남긴다.
- 일사 결측·일사 영인 날, 대상 설비 행이 하나도 없는 날(kwh_per_kw_mj면 설비용량이 빈 행이 있는 날도)은
  분자·분모에서 함께 빼고 사유별 일수를 남긴다.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Container, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from .common import ExcludedDays
from .csv_io import number
from .date_series import read_series
from .frames import COL_CAPACITY, COL_DATE, COL_FACILITY_ID, COL_GENERATION, Row
from .metrics import IRRADIANCE_COLUMN
from .selection import Period


@dataclass(frozen=True)
class EfficiencyDay:
    """효율 계산에 쓸 수 있는 하루. `by_facility`: 행이 있는 설비별 (발전량, 용량 × 일사).

    `missing`: 그날 데이터 기간 안인데 01 행이 없는 설비(값에 넣지 않았다).
    """

    day: str
    irradiance: float
    by_facility: Mapping[str, tuple[float, float]]
    missing: tuple[str, ...] = ()

    @property
    def generation(self) -> float:
        return sum(gen for gen, _ in self.by_facility.values())

    @property
    def capacity_irradiance(self) -> float:
        return sum(cap_irr for _, cap_irr in self.by_facility.values())


@dataclass(frozen=True)
class EfficiencyDays:
    """유효한 날(날짜 오름차순)과 뺀 날의 사유별 일수, 근거 행 수."""

    days: tuple[EfficiencyDay, ...]
    excluded: tuple[ExcludedDays, ...]
    weather_rows: int
    generation_rows: int


def efficiency_days(
    generation_rows: Sequence[Row],
    weather_rows: Sequence[Row],
    facility_ids: Sequence[str],
    periods: Mapping[str, tuple[date, date]],
    window: Period | None,
    per_capacity: bool,
    only_days: Container[str] | None = None,
) -> EfficiencyDays:
    """`generation_rows`는 대상 설비·기간으로 이미 고른 01 행이다(`facility_days.select_rows`).

    `per_capacity`(kwh_per_kw_mj)일 때만 설비용량이 필요하다. 용량이 빈 날은 `capacity_missing`으로 따로 센다.
    `only_days`(ISO 날짜)를 주면 그 날만 후보로 본다. 후보가 아닌 날은 뺀 날로 세지 않는다(조건을 만족한 날만 볼 때).
    """
    if window is None or not facility_ids:
        return EfficiencyDays((), (), 0, len(generation_rows))
    irradiance = read_series(weather_rows, IRRADIANCE_COLUMN, window)
    by_day: dict[str, dict[str, Row]] = defaultdict(dict)
    for row in generation_rows:
        by_day[row[COL_DATE]][row[COL_FACILITY_ID]] = row
    counts: dict[str, int] = defaultdict(int)
    days = []
    for offset in range(window.days):
        current = window.start + timedelta(days=offset)
        expected = [f for f in facility_ids if f in periods and periods[f][0] <= current <= periods[f][1]]
        if not expected:
            continue  # 그날 데이터 기간 안에 있는 설비가 없다(설비 제외는 members가 알린다)
        day = current.isoformat()
        if only_days is not None and day not in only_days:
            continue
        irr = irradiance.values.get(day)
        if irr is None:
            counts["irradiance_missing"] += 1
            continue
        if irr == 0:
            counts["irradiance_zero"] += 1
            continue
        present = {f: row for f in expected if (row := by_day[day].get(f)) is not None}
        if not present:
            counts["generation_missing"] += 1  # 대상 설비 행이 하나도 없는 날만 뺀다
            continue
        if per_capacity and any(number(row, COL_CAPACITY) is None for row in present.values()):
            counts["capacity_missing"] += 1
            continue
        pairs = {
            f: (number(row, COL_GENERATION) or 0.0, (number(row, COL_CAPACITY) or 0.0) * irr)  # 빈 발전량은 0
            for f, row in present.items()
        }
        days.append(EfficiencyDay(day, irr, pairs, tuple(f for f in expected if f not in present)))
    excluded = tuple(ExcludedDays(reason, n) for reason, n in sorted(counts.items()))
    return EfficiencyDays(tuple(days), excluded, irradiance.rows_read, len(generation_rows))


def efficiency_formula(base: str, per_capacity: bool) -> str:
    """효율 값의 `formula`. 데이터사전 계산 관례에 효율 규칙이 없어 팀이 정의를 세운다(명세 07 도전 문항).

    어떤 행을 더하고 어떤 날을 뺐는지 산식 뒤에 붙인다(데이터사전: 다른 방식은 figures.formula에 명시). 특히
    kwh_per_kw_mj 분모의 용량이 행이 있는 설비만인지 읽히게 적는다.
    """
    if per_capacity:
        kept = "분자·분모 모두 그날 01 행이 있는 설비만 더함(분모 용량 = 행이 있는 설비의 그날 설비용량, 빈 발전량은 0)"
        dropped = "일사 결측·0인 날, 대상 설비 행이 하나도 없는 날, 설비용량이 빈 행이 있는 날"
    else:
        kept = "분자는 그날 01 행이 있는 설비만 더함(빈 발전량은 0), 일사는 날짜당 한 번"
        dropped = "일사 결측·0인 날, 대상 설비 행이 하나도 없는 날"
    return f"{base}, {kept}, 제외: {dropped}"


def facility_efficiency_formula(base: str, per_capacity: bool) -> str:
    """설비별 효율 값의 `formula`. 분모에는 **그 설비 행이 있는 날**의 일사만 넣는다(`ratio`의 `facility_id`).

    그룹 날짜를 모두 분모에 넣으면 그 설비 행이 없는 날을 발전량 0으로 채운 셈이라 데이터사전 "행이 없는 날은
    보간하지 않는다"와 어긋난다(DEC-20261028-04 보완 8). 그룹 문구("대상 설비 행이 하나도 없는 날")로는 어느
    기준인지 읽히지 않아 따로 적는다.
    """
    denominator = "그 설비의 그날 설비용량 × 일사" if per_capacity else "일사"
    kept = f"분자·분모 모두 그 설비 01 행이 있는 날만 더함(분모 = {denominator}, 빈 발전량은 0)"
    dropped = "일사 결측·0인 날, 그 설비 행이 없는 날" + (", 설비용량이 빈 행이 있는 날" if per_capacity else "")
    return f"{base}, {kept}, 제외: {dropped}"


def ratio(days: Sequence[EfficiencyDay], per_capacity: bool, facility_id: str | None = None) -> float | None:
    """기간 합계끼리의 비율. 설비를 주면 그 설비만. 분모가 영이거나 날이 없으면 None(영을 만들지 않는다)."""
    numerator = denominator = 0.0
    for day in days:
        if facility_id and facility_id not in day.by_facility:
            continue
        parts = [day.by_facility[facility_id]] if facility_id else list(day.by_facility.values())
        numerator += sum(gen for gen, _ in parts)
        denominator += sum(cap_irr for _, cap_irr in parts) if per_capacity else day.irradiance
    return numerator / denominator if denominator else None
