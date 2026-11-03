"""리플레이 알림 판정 — 공개된 하루치 01과 이전 상태로 알림을 새로 만들거나 늘린다(순수 함수).

유형별 묶음 규칙은 근거표 생성기(`evidence/build.py`)의 같은 유형과 같다. 문장은 공개된 제공 자료의 사실만 쓴다
(API 수집본·최신 재확인 표현을 가져오지 않는다). 원인은 판정하지 않는다.

- MISSING_ROW: 00 설비 기간 안인데 그날 01 행이 없다. 같은 설비의 달력상 연속 날짜를 묶는다. 기간 밖은 누락이 아니다.
- ZERO_GEN: 01 발전량이 0이다. 달력상 연속 날짜를 묶는다.
- UNIT_CORRECTED: 01 단위보정이 Y다. 그 설비의 직전 01 행까지 같은 알림이면 늘린다(행이 없는 날은 건너뛴다).
- CAPACITY_CHANGE: 01 설비용량이 그 설비의 직전 01 행과 다르다. 하루짜리 알림이다.
- LOW_EFFICIENCY: 효율 저하일(원인 미확인). 판정은 `evidence/low_efficiency.py`(고정 알림과 같은 함수)이고, 그날까지
  공개된 01·02로 만든 직전 60일 효율만 쓴다. 달력상 연속 후보일을 묶는다. detail 키는 고정 알림의 `detail`과 같다.
- SOURCE_MISMATCH는 만들지 않는다(일별 실적 API가 있어야 판정할 수 있다).

알림 ID = `유형-설비ID-시작일`(세대 안에서 유일). 늘어나도 ID와 시작일은 그대로이고 끝날·일수만 바뀐다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from ..evidence import low_efficiency as le
from ..evidence import low_efficiency_alert as lea
from .source import Facility, GenRow


@dataclass(frozen=True)
class AlertType:
    code: str
    label: str
    level: str


TYPES = {
    t.code: t
    for t in (
        AlertType("MISSING_ROW", "발전량 행 누락", "확인 요청"),
        AlertType("ZERO_GEN", "발전량 0 기록", "확인 요청"),
        AlertType("CAPACITY_CHANGE", "설비용량 기록값 변경", "정보"),
        AlertType("UNIT_CORRECTED", "단위 보정 구간", "정보"),
        AlertType(le.TYPE_CODE, le.TYPE_LABEL, le.LEVEL),
    )
}
NO_CAUSE = "원인은 확인하지 않았습니다."


@dataclass(frozen=True)
class Span:
    """알림 하나의 현재 범위."""

    alert_id: str
    type: str
    facility_id: str
    start: date
    end: date
    days: int


@dataclass(frozen=True)
class LastRow:
    day: date
    capacity_kw: Decimal | None


@dataclass(frozen=True)
class State:
    """판정 전 상태: (유형, 설비ID)별 가장 최근 알림, 설비별 직전 01 행(판정하는 날 전).

    효율 저하일용: 설비별 직전 60일 효율(`efficiency`), 최근 3일 안에 끝난 행 누락·0 기록 알림(`recent`, 알림ID → 범위),
    설비별 가장 최근 효율 저하일 알림의 detail(`low_eff`, 이어 붙일 때 대표 비율·같은 날 설비를 이어 간다).
    """

    latest: Mapping[tuple[str, str], Span] = field(default_factory=dict)
    last_row: Mapping[str, LastRow] = field(default_factory=dict)
    efficiency: Mapping[str, Mapping[date, Decimal]] = field(default_factory=dict)
    recent: Mapping[str, Span] = field(default_factory=dict)
    low_eff: Mapping[str, dict] = field(default_factory=dict)


@dataclass(frozen=True)
class Change:
    kind: Literal["new", "extend"]
    span: Span  # 바뀐 뒤
    day: date  # 이번에 더한 날짜
    evidence: dict  # 그날 근거(alert_days)
    observed_fact: str
    next_action: str
    detail: dict  # 알림 전체에 붙는 값(용량 변경 전후)


def jnum(value: Decimal | None) -> int | float | str | None:
    """Decimal → JSON 숫자. 숫자로 바꾸면 값이 달라지면 문자열로 둔다."""
    if value is None:
        return None
    number = int(value) if value == value.to_integral_value() else float(value)
    return number if Decimal(repr(number)) == value else str(value)


def num(value: Decimal | None) -> str:
    return "-" if value is None else format(value.normalize(), ",f")


def period(start: date, end: date) -> str:
    return start.isoformat() if start == end else f"{start}~{end}"


def _text(t: str, facility: Facility, span: Span, detail: dict) -> tuple[str, str]:
    where = f"{facility.label}의 {period(span.start, span.end)}"
    if t == "MISSING_ROW":
        return (
            f"{where} 발전량 행이 제공 발전량 자료에서 확인되지 않았습니다({span.days}일).",
            f"제공 자료는 고치지 않고 행 없음으로 둡니다(보간·0 채우기 없음). {NO_CAUSE}",
        )
    if t == "ZERO_GEN":
        return f"{where} 발전량이 0 kWh로 기록되어 있습니다({span.days}일).", f"기록된 0 값을 그대로 씁니다. {NO_CAUSE}"
    if t == "UNIT_CORRECTED":
        return (
            f"{where} 발전량 행에 단위 보정(÷1,000) 표시가 있습니다({span.days}일).",
            "보정된 01 발전량을 그대로 씁니다. 추가 조치 없음.",
        )
    fact = f"{facility.label}의 설비용량 기록값이 {detail['from_kw_text']} → {detail['to_kw_text']} kW로 바뀌었습니다({span.start}부터)."
    if detail["previous_row_date"] != (span.start - timedelta(days=1)).isoformat():
        fact += f" 직전 기록일은 {detail['previous_row_date']}입니다(그 사이 행 없음, 이전 기록 대비 변경)."
    return fact, "추가 조치 없음. 변경 이유는 조사하지 않으며 변경을 오류나 운영 이상으로 판정하지 않습니다."


def _change(t: str, facility: Facility, day: date, prev: Span | None, joins: bool, evidence: dict, detail=None):
    if prev is not None and joins:
        span = replace(prev, end=day, days=prev.days + 1)
        kind = "extend"
    else:
        span = Span(f"{t}-{facility.facility_id}-{day}", t, facility.facility_id, day, day, 1)
        kind = "new"
    detail = detail or {}
    fact, action = _text(t, facility, span, detail)
    shown = {k: v for k, v in detail.items() if not k.endswith("_text")}
    return Change(kind, span, day, evidence, fact, action, shown)


def _row_evidence(row: GenRow) -> dict:
    status = "zero" if row.generation_kwh == 0 else ("value_missing" if row.generation_kwh is None else "value")
    return {
        "status": status,
        "generation_kwh": jnum(row.generation_kwh),
        "raw_generation_kwh": jnum(row.raw_generation_kwh),
        "capacity_kw": jnum(row.capacity_kw),
        "unit_flag": row.unit_flag,
    }


def _gen(row: GenRow) -> le.GenDay:
    return le.GenDay(row.generation_kwh, row.capacity_kw)


def judge_low_efficiency(
    day: date, facilities: Iterable[Facility], rows: Mapping[str, GenRow], state: State, weather: le.Weather | None
) -> list[le.DayJudgement]:
    """그날 01 행이 있는 설비마다 효율 저하일 판정(고정 결과의 판정 상태와 같은 값)."""
    return [
        le.judge_day(f.facility_id, day, _gen(rows[f.facility_id]), weather, state.efficiency.get(f.facility_id, {}))
        for f in facilities
        if f.facility_id in rows
    ]


def _low_efficiency(day: date, facilities, rows, state: State, weather) -> list[Change]:
    judged = [j for j in judge_low_efficiency(day, facilities, rows, state, weather) if j.is_candidate]
    candidates = {j.facility_id for j in judged}
    by_id = {f.facility_id: f for f in facilities}
    labels = {f.facility_id: f.label for f in facilities}
    yesterday = day - timedelta(days=1)
    out = []
    for j in judged:
        fid, facility = j.facility_id, by_id[j.facility_id]
        prev = state.latest.get((le.TYPE_CODE, fid))
        if prev is not None and prev.end == yesterday:
            span, kind = replace(prev, end=day, days=prev.days + 1), "extend"
            detail = lea.fold(state.low_eff[fid], j, candidates - {fid})
        else:
            span, kind = Span(f"{le.TYPE_CODE}-{fid}-{day}", le.TYPE_CODE, fid, day, day, 1), "new"
            known = [lea.PriorAlert(s.alert_id, s.type, s.facility_id, s.start, s.end) for s in state.recent.values()]
            detail = lea.fold(None, j, candidates - {fid}, lea.prior_alerts(fid, day, known))
        detail = lea.finish(detail, labels)
        out.append(
            Change(
                kind, span, day, lea.day_evidence(j), lea.observed_fact(facility.label, detail), lea.NEXT_ACTION, detail
            )
        )
    return out


def detect(
    day: date,
    facilities: Iterable[Facility],
    rows: Mapping[str, GenRow],
    state: State,
    weather: le.Weather | None = None,
) -> list[Change]:
    """하루 판정. `rows` = 그날 공개된 01(설비ID → 행), `weather` = 그날 02, `state` = 그 전날까지의 상태."""
    facilities = tuple(facilities)
    yesterday = day - timedelta(days=1)
    changes: list[Change] = []
    for facility in facilities:
        fid = facility.facility_id
        row = rows.get(fid)
        latest = {t: state.latest.get((t, fid)) for t in TYPES}
        last = state.last_row.get(fid)
        if row is None:
            if facility.in_period(day):
                prev = latest["MISSING_ROW"]
                ev = {"status": "missing_row"}
                changes.append(_change("MISSING_ROW", facility, day, prev, prev and prev.end == yesterday, ev))
            continue
        ev = _row_evidence(row)
        if row.generation_kwh == 0:
            prev = latest["ZERO_GEN"]
            changes.append(_change("ZERO_GEN", facility, day, prev, prev and prev.end == yesterday, ev))
        if row.unit_corrected:
            prev = latest["UNIT_CORRECTED"]
            joins = prev is not None and last is not None and prev.end == last.day
            changes.append(_change("UNIT_CORRECTED", facility, day, prev, joins, ev))
        if last is not None and row.capacity_kw != last.capacity_kw:
            detail = {
                "from_kw": jnum(last.capacity_kw),
                "to_kw": jnum(row.capacity_kw),
                "previous_row_date": last.day.isoformat(),
                "from_kw_text": num(last.capacity_kw),
                "to_kw_text": num(row.capacity_kw),
            }
            evidence = {
                **ev,
                "previous_capacity_kw": detail["from_kw"],
                "previous_row_date": detail["previous_row_date"],
            }
            changes.append(_change("CAPACITY_CHANGE", facility, day, None, False, evidence, detail))
    return changes + _low_efficiency(day, facilities, rows, state, weather)


def next_state(
    state: State, day: date, rows: Mapping[str, GenRow], changes: Iterable[Change], weather: le.Weather | None = None
) -> State:
    """그날 판정 뒤 상태(다음 날 판정에 쓴다)."""
    latest = dict(state.latest)
    recent = {k: s for k, s in state.recent.items() if s.end >= day - timedelta(days=le.PRIOR_ALERT_DAYS - 1)}
    low_eff = dict(state.low_eff)
    for change in changes:
        latest[(change.span.type, change.span.facility_id)] = change.span
        if change.span.type in le.PRIOR_TYPES:
            recent[change.span.alert_id] = change.span
        if change.span.type == le.TYPE_CODE:
            low_eff[change.span.facility_id] = change.detail
    last_row = dict(state.last_row)
    efficiency = {fid: dict(h) for fid, h in state.efficiency.items()}
    for fid, row in rows.items():
        last_row[fid] = LastRow(day, row.capacity_kw)
        le.remember(efficiency.setdefault(fid, {}), day, _gen(row), weather)
    return State(latest, last_row, efficiency, recent, low_eff)
