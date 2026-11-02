"""효율 저하일 탐지(원인 미확인)의 적용 여부 — 확인사항 절 `low_efficiency`(v2 2-5: 미적용과 0건을 구분).

후보 수는 받은 알림 스냅샷의 효율 저하일 알림 날짜에서 센다(`alerts.low_efficiency_days`).
적용 여부는 고정 근거표·리플레이와 같은 판정 함수(`evidence.low_efficiency.judge_all`, DEC-20261031-02 규칙 v1)를
보고서 종료일까지 자른 01·02로 다시 돌려 정한다. 기간 첫날의 직전 60일부터 넣어야 비교일이 같아진다.

- 기간에 판정한 설비-일(후보·후보 아님)이 하나라도 있거나 효율 저하일 알림이 있으면 "적용"(후보 0건일 수 있음).
- 하나도 없으면 "미적용"과 판정하지 못한 사유(많은 순 2개). 예: 2026년(기상 자료 없음), 일사 관측 직후(비교일 부족).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from ..evidence import low_efficiency as le
from .facilities import FacilityState, GenIndex
from .inputs import WeatherRecord
from .period import Window
from .wording import LOW_EFF_NAME, LOW_EFF_REASONS


@dataclass(frozen=True)
class Judged:
    """기간 안 설비-일 판정 결과 요약."""

    judged: int  # 후보·후보 아님
    candidates: int
    reasons: Counter  # 판정하지 못한 사유 → 설비-일 수


def judge_period(
    index: GenIndex, states: Sequence[FacilityState], window: Window, weather: Mapping[date, WeatherRecord]
) -> Judged:
    first = window.start - timedelta(days=le.WINDOW_DAYS)
    ids = {s.facility_id for s in states}
    gen = {
        (f, d): le.GenDay(r.kwh, r.capacity_kw) for (f, d), r in index.items() if f in ids and first <= d <= window.end
    }
    days = {
        d: le.Weather(w.cloud, w.precipitation, w.irradiance) for d, w in weather.items() if first <= d <= window.end
    }
    inside = [j for j in le.judge_all(gen, days) if window.contains(j.day)]
    judged = [j for j in inside if j.status != le.NOT_JUDGED]
    return Judged(
        judged=len(judged),
        candidates=sum(j.is_candidate for j in judged),
        reasons=Counter(j.reason for j in inside if j.status == le.NOT_JUDGED),
    )


def low_efficiency_section(result: Judged, alert_days: int) -> dict:
    if result.judged or alert_days:
        return {
            "status": "applied",
            "label": f"{LOW_EFF_NAME}: 적용 · 판정 {result.judged}설비·일",
            "facility_days": alert_days,
        }
    top = [LOW_EFF_REASONS.get(code, code) for code, _ in result.reasons.most_common(2)] or ["발전량 기록 없음"]
    return {"status": "not_applied", "label": f"{LOW_EFF_NAME}: 미적용 · {'·'.join(top)}", "facility_days": None}
