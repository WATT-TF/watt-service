"""효율 저하일 탐지(원인 미확인) — 판정 순수 함수 (DEC-20261031-02, 규칙 v1).

고정 알림(`evidence/build.py`)과 리플레이(`replay/alerts.py`)가 이 모듈 하나를 같이 쓴다.
입력은 제공 01(발전량·설비용량)과 02(기상)의 값이고, 파일·DB는 읽지 않는다.

- 효율 = 발전량_kWh ÷ (설비용량_kW × 일사합), 기존 kwh_per_kw_mj(`query/efficiency.py`)와 같은 정의.
- 비교일 = 같은 설비의 대상일 전 60일(D-60~D-1) 중 효율을 계산할 수 있는 맑은 날. 대상일과 그 뒤 날은 넣지 않는다.
- 기준값 = 비교일 효율의 중앙값. 비교일 발전량이 0이거나 비어 있으면 0으로 넣는다(기존 효율 규칙).
- 후보 = 대상일 효율 ÷ 기준값 ≤ 0.6. 원인은 판정하지 않는다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import Any

from watt_data.query.metrics import IRRADIANCE_COLUMN, WEATHER_OUTPUT_METRICS

RULE_VERSION = "v1"
TYPE_CODE = "LOW_EFFICIENCY"
TYPE_LABEL = "효율 저하일"
LEVEL = "확인 요청"

# v1 설정값(결정 5). 후보 수를 맞추려고 바꾸지 않는다
RATIO_LIMIT = Decimal("0.6")
WINDOW_DAYS = 60
MIN_COMPARISON_DAYS = 7
PRIOR_ALERT_DAYS = 3
CLOUD_LIMIT = Decimal(2)
PRIOR_TYPES = ("MISSING_ROW", "ZERO_GEN")
UNIT_CAVEAT = "UNIT_CORRECTED_2025H1"
UNIT_PERIOD = (date(2025, 1, 1), date(2025, 6, 30))

# 판정 상태(영문 코드, 화면 라벨은 be·fe)
CANDIDATE = "candidate"
NOT_CANDIDATE = "not_candidate"
NOT_JUDGED = "not_judged"
STATUSES = (CANDIDATE, NOT_CANDIDATE, NOT_JUDGED)

# 판정하지 않는 사유(판정 순서대로)
NO_WEATHER = "no_weather"  # 02 행이 없거나 운량·강수 값이 비어 있음(2026년)
NOT_CLEAR_DAY = "not_clear_day"
NO_IRRADIANCE = "no_irradiance"  # 일사 결측·0
NO_CAPACITY = "no_capacity"
ZERO_GENERATION = "zero_generation"  # 대상일 발전량 0 → 기존 ZERO_GEN 알림이 맡는다
GENERATION_MISSING = "generation_missing"  # 대상일 발전량이 빈 행
FEW_COMPARISON_DAYS = "few_comparison_days"
BASELINE_NONPOSITIVE = "baseline_nonpositive"
REASONS = (
    NO_WEATHER,
    NOT_CLEAR_DAY,
    NO_IRRADIANCE,
    NO_CAPACITY,
    ZERO_GENERATION,
    GENERATION_MISSING,
    FEW_COMPARISON_DAYS,
    BASELINE_NONPOSITIVE,
)

# 02 열 이름은 지표 정의에서 읽는다(운량은 단위 '할', 강수는 단위 'mm'인 지표)
_BY_UNIT = {metric.unit: metric.column for metric in WEATHER_OUTPUT_METRICS}
CLOUD_COLUMN = _BY_UNIT["할"]
RAIN_COLUMN = _BY_UNIT["mm"]
WEATHER_COLUMNS = (CLOUD_COLUMN, RAIN_COLUMN, IRRADIANCE_COLUMN)


@dataclass(frozen=True)
class Weather:
    cloud: Decimal | None
    rain: Decimal | None
    irradiance: Decimal | None


@dataclass(frozen=True)
class GenDay:
    """01 한 행(행이 있는 날만)."""

    generation_kwh: Decimal | None
    capacity_kw: Decimal | None


@dataclass(frozen=True)
class DayJudgement:
    facility_id: str
    day: date
    status: str
    reason: str | None
    efficiency: Decimal | None = None
    baseline: Decimal | None = None
    ratio: Decimal | None = None
    comparison_days: int | None = None
    comparison_zero_days: int | None = None
    comparison_start: date | None = None  # 실제로 쓴 비교일의 처음·끝
    comparison_end: date | None = None
    unit_corrected: bool = False  # 대상일이나 실제로 쓴 비교일이 2025-01-01~06-30
    weather: Weather | None = None

    @property
    def is_candidate(self) -> bool:
        return self.status == CANDIDATE


def to_decimal(value: Any) -> Decimal | None:
    """CSV 문자열·Decimal·None → Decimal. 빈 문자열은 None."""
    if value is None or isinstance(value, Decimal):
        return value
    text = str(value).strip()
    return Decimal(text) if text else None


def weather_from_row(row: Mapping[str, Any] | None) -> Weather | None:
    if row is None:
        return None
    return Weather(*(to_decimal(row.get(column)) for column in WEATHER_COLUMNS))


def gen_from_row(generation: Any, capacity: Any) -> GenDay:
    return GenDay(to_decimal(generation), to_decimal(capacity))


def in_unit_period(day: date) -> bool:
    return UNIT_PERIOD[0] <= day <= UNIT_PERIOD[1]


def day_efficiency(gen: GenDay, weather: Weather | None) -> tuple[str | None, Decimal | None]:
    """(판정하지 않는 사유, 효율). 사유가 None이면 효율을 계산했다(발전량이 비면 0, 기존 효율 규칙)."""
    if weather is None or weather.cloud is None or weather.rain is None:
        return NO_WEATHER, None
    if not (weather.cloud <= CLOUD_LIMIT and weather.rain == 0):
        return NOT_CLEAR_DAY, None
    if weather.irradiance is None or weather.irradiance <= 0:
        return NO_IRRADIANCE, None
    if gen.capacity_kw is None or gen.capacity_kw <= 0:
        return NO_CAPACITY, None
    return None, (gen.generation_kwh or Decimal(0)) / (gen.capacity_kw * weather.irradiance)


def judge_day(
    facility_id: str, day: date, gen: GenDay, weather: Weather | None, history: Mapping[date, Decimal]
) -> DayJudgement:
    """하루 판정. `history` = 같은 설비의 날짜별 효율(비교일 후보). D-60~D-1 밖의 값은 쓰지 않는다."""
    reason, efficiency = day_efficiency(gen, weather)
    if reason is None and gen.generation_kwh is None:
        reason = GENERATION_MISSING
    elif reason is None and gen.generation_kwh == 0:
        reason = ZERO_GENERATION
    if reason is not None:
        return DayJudgement(facility_id, day, NOT_JUDGED, reason, weather=weather)
    first = day - timedelta(days=WINDOW_DAYS)
    used = sorted((d, v) for d, v in history.items() if first <= d < day)
    values = [v for _, v in used]
    base = dict(
        efficiency=efficiency,
        comparison_days=len(used),
        comparison_zero_days=sum(v == 0 for v in values),
        comparison_start=used[0][0] if used else None,
        comparison_end=used[-1][0] if used else None,
        unit_corrected=in_unit_period(day) or any(in_unit_period(d) for d, _ in used),
        weather=weather,
    )
    if len(used) < MIN_COMPARISON_DAYS:
        return DayJudgement(facility_id, day, NOT_JUDGED, FEW_COMPARISON_DAYS, **base)
    baseline = median(values)
    if baseline <= 0:
        return DayJudgement(facility_id, day, NOT_JUDGED, BASELINE_NONPOSITIVE, baseline=baseline, **base)
    ratio = efficiency / baseline
    status = CANDIDATE if ratio <= RATIO_LIMIT else NOT_CANDIDATE
    return DayJudgement(facility_id, day, status, None, baseline=baseline, ratio=ratio, **base)


def step(
    facility_id: str, day: date, gen: GenDay, weather: Weather | None, history: dict[date, Decimal]
) -> DayJudgement:
    """판정한 뒤 그날 효율을 `history`에 더하고 비교 기간 밖 값을 지운다(다음 날 판정용, 날짜 오름차순으로 부른다)."""
    judgement = judge_day(facility_id, day, gen, weather, history)
    _, efficiency = day_efficiency(gen, weather)
    if efficiency is not None:
        history[day] = efficiency
    for old in [d for d in history if d <= day - timedelta(days=WINDOW_DAYS)]:
        del history[old]
    return judgement


def judge_all(gen: Mapping[tuple[str, date], GenDay], weather: Mapping[date, Weather]) -> list[DayJudgement]:
    """01 행마다 판정(설비·날짜 순). 고정 결과용. 리플레이는 날마다 `step`을 부른다."""
    histories: dict[str, dict[date, Decimal]] = {}
    out = []
    for (fid, day), row in sorted(gen.items()):
        out.append(step(fid, day, row, weather.get(day), histories.setdefault(fid, {})))
    return out


# ---------- 알림 묶음 ----------


def _q(value: Decimal | None, places: int) -> float | None:
    if value is None:
        return None
    return float(value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))


def percent(ratio: Decimal) -> str:
    return format((ratio * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP), "f")


def status_record(j: DayJudgement) -> dict:
    """판정 상태 1행(결과 파일·리플레이 공통 키)."""
    return {
        "facility_id": j.facility_id,
        "date": j.day.isoformat(),
        "status": j.status,
        "reason": j.reason,
        "efficiency": _q(j.efficiency, 6),
        "baseline": _q(j.baseline, 6),
        "ratio": _q(j.ratio, 4),
        "comparison_days": j.comparison_days,
        "comparison_zero_days": j.comparison_zero_days,
        "rule_version": RULE_VERSION,
    }


def day_evidence(j: DayJudgement) -> dict:
    """후보일 하나의 근거(알림 detail.daily와 리플레이 alert_days.evidence가 같은 키)."""
    w = j.weather
    return {
        "date": j.day.isoformat(),
        "efficiency": _q(j.efficiency, 6),
        "baseline": _q(j.baseline, 6),
        "ratio": _q(j.ratio, 4),
        "comparison_days": j.comparison_days,
        "comparison_zero_days": j.comparison_zero_days,
        "comparison_start": j.comparison_start.isoformat() if j.comparison_start else None,
        "comparison_end": j.comparison_end.isoformat() if j.comparison_end else None,
        "cloud": _q(w.cloud, 1) if w else None,
        "rain_mm": _q(w.rain, 1) if w else None,
        "irradiance_mj": _q(w.irradiance, 2) if w else None,
    }


@dataclass(frozen=True)
class PriorAlert:
    alert_id: str
    type: str
    facility_id: str
    start: date
    end: date


def prior_alerts(facility_id: str, start: date, alerts: Iterable[PriorAlert]) -> list[dict]:
    """알림 시작일 직전 3일(D-3~D-1) 안에 끝난 같은 설비의 행 누락·0 기록 알림."""
    low, high = start - timedelta(days=PRIOR_ALERT_DAYS), start - timedelta(days=1)
    found = sorted(
        (a for a in alerts if a.facility_id == facility_id and a.type in PRIOR_TYPES and low <= a.end <= high),
        key=lambda a: (a.start, a.alert_id),
    )
    return [{"alert_id": a.alert_id, "start": a.start.isoformat(), "end": a.end.isoformat()} for a in found]


def fold(detail: Mapping | None, j: DayJudgement, same_day: Iterable[str], prior: Sequence[dict] = ()) -> dict:
    """후보일 하나를 알림 detail에 더한다(첫날이면 detail=None, `prior`는 첫날에만 쓴다)."""
    old = dict(detail) if detail else {}
    daily = [*old.get("daily", []), day_evidence(j)]
    lowest = min(daily, key=lambda d: (d["ratio"], d["date"]))
    caveats = set(old.get("data_caveats", [])) | ({UNIT_CAVEAT} if j.unit_corrected else set())
    return {
        "rule_version": RULE_VERSION,
        "representative_ratio": lowest["ratio"],
        "representative_date": lowest["date"],
        "data_caveats": sorted(caveats),
        "prior_alerts": list(old.get("prior_alerts", prior)),
        "same_day_facilities": sorted(set(old.get("same_day_facilities", [])) | set(same_day)),
        "daily": daily,
    }


def _span(start: str, end: str) -> str:
    return start if start == end else f"{start}~{end}"


def observed_fact(label: str, detail: Mapping) -> str:
    daily = detail["daily"]
    start, end = daily[0]["date"], daily[-1]["date"]
    if len(daily) == 1:
        d = daily[0]
        return (
            f"{label}의 {start} 일사량 대비 효율이 직전 {WINDOW_DAYS}일 맑은 날 {d['comparison_days']}일 "
            f"중앙값의 {percent(Decimal(str(d['ratio'])))}%였습니다."
        )
    return (
        f"{label}의 {start}~{end}({len(daily)}일) 일사량 대비 효율이 직전 {WINDOW_DAYS}일 맑은 날 중앙값보다 낮았습니다. "
        f"가장 낮은 날은 {detail['representative_date']}({percent(Decimal(str(detail['representative_ratio'])))}%)입니다."
    )


def comparison_text(detail: Mapping, labels: Mapping[str, str]) -> str:
    """같이 보여 주는 사실(원인 설명이 아님)."""
    low = next(d for d in detail["daily"] if d["date"] == detail["representative_date"])
    parts = [
        f"{low['date']}의 비교일은 {_span(low['comparison_start'], low['comparison_end'])} 중 "
        f"맑은 날 {low['comparison_days']}일이고, 그중 발전량 0 기록은 {low['comparison_zero_days']}일입니다."
    ]
    if detail["same_day_facilities"]:
        names = ", ".join(labels.get(f, f) for f in detail["same_day_facilities"])
        parts.append(f"같은 날 {names}도 이 기준에 해당했습니다. 모두 원인은 확인하지 않았습니다.")
    for a in detail["prior_alerts"]:
        parts.append(f"직전에 기록된 알림: {a['alert_id']}({_span(a['start'], a['end'])}).")
    if UNIT_CAVEAT in detail["data_caveats"]:
        parts.append(f"계산에 2025-01-01~06-30 단위 보정값(01)이 들어갔습니다(data_caveats: {UNIT_CAVEAT}).")
    return " ".join(parts)


NEXT_ACTION = "원인은 확인하지 않았습니다. 담당자 확인이 필요한 날로 표시합니다."
LIMITATIONS = [
    "원인은 판정하지 않음(효율 저하일 탐지, 원인 미확인)",
    "발전량이 일사량에 비례한다고 보는 근사이며, 고장 이력 같은 정답이 없어 정확도를 말하지 않음",
    "앞선 후보일도 다음 날의 비교일에 들어감(규칙 v1)",
    "일사 자료가 없는 날과 기상 자료가 없는 2026년은 판정하지 않음(판정 상태 not_judged)",
]
