"""효율 저하일 알림 묶음·문장·판정 상태 출력 (DEC-20261031-02). 판정은 `low_efficiency`.

고정 알림(`build.py`)과 리플레이(`replay/alerts.py`)가 같은 `fold`·문장 함수를 써서 detail 키와 문장이 같다.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from watt_data.evidence.low_efficiency import (
    LEVEL,
    PRIOR_ALERT_DAYS,
    PRIOR_TYPES,
    REASONS,
    RULE_VERSION,
    STATUSES,
    TYPE_CODE,
    TYPE_LABEL,
    UNIT_CAVEAT,
    WINDOW_DAYS,
    DayJudgement,
    gen_from_row,
    judge_all,
    weather_from_row,
)
from watt_data.evidence.output import runs_of

WEATHER_FILE = "02_보령ASOS_일별집계.csv"
STATUS_FILE = "low_efficiency_status.jsonl"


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
            f"{label}의 {start} 일사량 대비 효율(kWh/kW/MJ)이 직전 {WINDOW_DAYS}일 맑은 날 {d['comparison_days']}일 "
            f"중앙값의 {percent(Decimal(str(d['ratio'])))}%였습니다."
        )
    return (
        f"{label}의 {start}~{end}({len(daily)}일) 일사량 대비 효율(kWh/kW/MJ)이 직전 {WINDOW_DAYS}일 맑은 날 중앙값보다 낮았습니다. "
        f"가장 낮은 날은 {detail['representative_date']}({percent(Decimal(str(detail['representative_ratio'])))}%)입니다."
    )


def comparison_text(detail: Mapping, labels: Mapping[str, str]) -> str:
    """같이 보여 주는 사실(원인 설명이 아님)."""
    low = next(d for d in detail["daily"] if d["date"] == detail["representative_date"])
    day = date.fromisoformat(low["date"])
    window = _span((day - timedelta(days=WINDOW_DAYS)).isoformat(), (day - timedelta(days=1)).isoformat())
    parts = [
        f"{low['date']}의 비교일은 직전 {WINDOW_DAYS}일({window}) 중 맑은 날 {low['comparison_days']}일이고, "
        f"그중 발전량 0 기록은 {low['comparison_zero_days']}일입니다."
    ]
    if detail["same_day_facilities"]:
        names = ", ".join(labels.get(f, f) for f in detail["same_day_facilities"])
        parts.append(f"같은 날 {names}도 이 기준에 해당했습니다. 모두 원인은 확인하지 않았습니다.")
    for a in detail["prior_alerts"]:
        parts.append(f"직전에 기록된 알림: {a['alert_id']}({_span(a['start'], a['end'])}).")
    if UNIT_CAVEAT in detail["data_caveats"]:
        parts.append(f"계산에 2025-01-01~06-30 단위 보정값(01)이 들어갔습니다(data_caveats: {UNIT_CAVEAT}).")
    return " ".join(parts)


def finish(detail: Mapping, labels: Mapping[str, str]) -> dict:
    """알림에 싣는 detail = `fold` 결과 + 비교 근거 문장(고정·리플레이 같은 키)."""
    return {**detail, "comparison_text": comparison_text(detail, labels)}


NEXT_ACTION = "원인은 확인하지 않았습니다. 담당자 확인이 필요한 날로 표시합니다."
LIMITATIONS = [
    "원인은 판정하지 않음(효율 저하일 탐지, 원인 미확인)",
    "발전량이 일사량에 비례한다고 보는 근사이며, 고장 이력 같은 정답이 없어 정확도를 말하지 않음",
    "앞선 후보일도 다음 날의 비교일에 들어감(규칙 v1)",
    "일사 자료가 없는 날과 기상 자료가 없는 2026년은 판정하지 않음(판정 상태 not_judged)",
]


# ---------- 고정 결과(build.py) ----------


def judge_files(weather_path: Path, f01: Mapping[tuple[str, str], Mapping[str, str]]) -> list[DayJudgement]:
    """제공 02 파일과 01 행(설비ID, 일자 문자열 → 행)으로 01 행마다 판정."""
    weather = {}
    with open(weather_path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            day = date.fromisoformat(r["일자"])
            if day in weather:
                raise ValueError(f"02에 같은 날짜 행이 둘: {day}")
            weather[day] = weather_from_row(r)
    gen = {(fid, date.fromisoformat(d)): gen_from_row(r["발전량_kWh"], r["설비용량_kW"]) for (fid, d), r in f01.items()}
    return judge_all(gen, weather)


def add_alerts(add: Callable, judged: Sequence[DayJudgement], alerts: Sequence[Mapping], labels: Mapping[str, str]):
    """후보일을 설비별로 이어 묶어 `add`(build.py의 알림 추가 함수)로 넣는다. `alerts` = 앞서 만든 알림(직전 알림용)."""
    cand_on = defaultdict(set)
    for j in judged:
        if j.is_candidate:
            cand_on[j.day].add(j.facility_id)
    earlier = [
        PriorAlert(
            x["알림ID"], x["유형코드"], x["설비ID"], date.fromisoformat(x["시작"]), date.fromisoformat(x["종료"])
        )
        for x in alerts
    ]
    for fid in sorted(labels):
        days = {j.day.isoformat(): j for j in judged if j.facility_id == fid and j.is_candidate}
        for ds in runs_of(sorted(days)):
            detail = None
            for i, d in enumerate(ds):
                prior = prior_alerts(fid, days[d].day, earlier) if i == 0 else ()
                detail = fold(detail, days[d], cand_on[days[d].day] - {fid}, prior)
            detail = finish(detail, labels)
            fact = observed_fact(labels[fid], detail)
            add(
                TYPE_CODE,
                TYPE_LABEL,
                LEVEL,
                fid,
                ds,
                fact,
                detail["comparison_text"],
                NEXT_ACTION,
                list(LIMITATIONS),
                [],
                detail,
            )


def write_status(path: Path, build_id: str, judged: Iterable[DayJudgement]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for j in judged:
            f.write(json.dumps({"build_id": build_id, **status_record(j)}, ensure_ascii=False) + "\n")


def summary(judged: Sequence[DayJudgement]) -> dict:
    """build_info.low_efficiency: 규칙 버전, 판정 상태 파일과 상태·사유별 건수."""
    return {
        "rule_version": RULE_VERSION,
        "file": STATUS_FILE,
        "rows": len(judged),
        "status": {s: sum(j.status == s for j in judged) for s in STATUSES},
        "reasons": {r: sum(j.reason == r for j in judged) for r in REASONS},
    }
