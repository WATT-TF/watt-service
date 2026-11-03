"""기간 집계 — 대상 설비·기간의 01 행과 03 SMP로 합계·평균·추정 정산액을 낸다(README 59~66행).

- 발전량·추정 정산액 합계 = 일별 값의 합. 추정 정산액은 행마다 발전량 × 그날 `SMP_주간평균_07to18`이고
  "기간 발전량 × 기간 평균 SMP"로 계산하지 않는다(README 60행). 반올림하지 않는다(표시 때만).
- 일평균 발전량 = 날짜별 설비 합계의 날짜 평균, 행이 하나라도 있는 날만 센다(README 64행, `get_generation`과 같음).
- 평균 이용률 = 01 `이용률` 설비-일 단순평균 × 100(README 61행). 여러 설비를 묶어도 같다.
- SMP 기간 평균 = 날짜별 값의 단순평균(README 63행).
SMP 값이 없는 날은 값을 만들 수 없으므로(07 원칙 ②) 입력 검사 실패로 멈춘다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .errors import ReportCheckFailed
from .facilities import FacilityState, GenIndex, facility_period, rows_for
from .inputs import GenRecord, ReportData
from .period import Window

ZERO = Decimal(0)


def smp_index(data: ReportData) -> dict[date, Decimal | None]:
    index: dict[date, Decimal | None] = {}
    for row in data.smp:
        index.setdefault(row.day, row.daytime_mean)
    return index


def require_smp(smp: Mapping[date, Decimal | None], days: Iterable[date]) -> None:
    missing = [d.isoformat() for d in days if smp.get(d) is None]
    if missing:
        raise ReportCheckFailed("input_check", "smp_missing", {"dates": missing})


@dataclass(frozen=True)
class Totals:
    """설비 묶음·기간 하나의 집계(반올림 전)."""

    window: Window
    facility_ids: tuple[str, ...]
    rows: tuple[GenRecord, ...]
    generation_kwh: Decimal
    settlement_won: Decimal
    daily_kwh: dict[date, Decimal]  # 행이 있는 날만
    capacity_factor_pct: Decimal | None
    missing: tuple[tuple[str, date], ...]
    zero: tuple[tuple[str, date], ...]

    @property
    def daily_mean_kwh(self) -> Decimal | None:
        return self.generation_kwh / len(self.daily_kwh) if self.daily_kwh else None


def totals(
    index: GenIndex,
    smp: Mapping[date, Decimal | None],
    states: Sequence[FacilityState],
    window: Window,
) -> Totals:
    require_smp(smp, window.dates())
    ids = tuple(s.facility_id for s in states)
    rows = rows_for(index, ids, window)
    daily: dict[date, Decimal] = {}
    for row in rows:
        daily[row.day] = daily.get(row.day, ZERO) + (row.kwh or ZERO)
    utilization = [r.utilization for r in rows if r.utilization is not None]
    missing, zero = [], []
    for state in states:
        period = facility_period(index, state, window)
        missing.extend((state.facility_id, d) for d in period.missing)
        zero.extend((state.facility_id, r.day) for r in period.zero_rows)
    return Totals(
        window=window,
        facility_ids=ids,
        rows=rows,
        generation_kwh=sum((r.kwh or ZERO for r in rows), ZERO),
        settlement_won=sum(((r.kwh or ZERO) * smp[r.day] for r in rows), ZERO),  # type: ignore[operator]
        daily_kwh=daily,
        capacity_factor_pct=sum(utilization, ZERO) / len(utilization) * 100 if utilization else None,
        missing=tuple(sorted(missing, key=lambda x: (x[1], x[0]))),
        zero=tuple(sorted(zero, key=lambda x: (x[1], x[0]))),
    )


def smp_mean(smp: Mapping[date, Decimal | None], window: Window) -> Decimal:
    require_smp(smp, window.dates())
    values = [smp[d] for d in window.dates()]
    return sum(values, ZERO) / len(values)  # type: ignore[arg-type]
