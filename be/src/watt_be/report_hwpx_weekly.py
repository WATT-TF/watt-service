"""한글(HWPX) 주간 보고서 내용: 저장된 주간 본문(계약 v1.0) → 문단·표·일별 그림 막대. 계산하지 않는다(display 그대로).

- 비교 기간이 전주 하나라 월간의 증감률 그림 대신 일별 발전량(이번 주 · 전주 같은 요일) 그림과 일별 표를 둔다.
- 주요 지표 비교 표·알림 표·※ 참고는 월간(report_hwpx_fields)과 같은 함수로 만든다. 일평균 발전량은 본문 비교 방식이 daily_mean.
- SMP 는 본문에 증감 값이 없어 표에 넣지 않고 이번 주 · 전주 값만 한 줄로 쓴다. 정산액 관계 문장은 주간 본문에 없다.
- 일사·강수는 이 주에 관측값이 하루라도 있을 때만 일별 표 칸을 둔다(2026년은 기상 미제공).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .report_hwpx_fields import (
    Author,
    Row,
    _alert_rows,
    _alerts_line,
    _Body,
    _compare_rows,
    _facility_rows,
    _meta,
    _notes,
)
from .report_view import overview, title_parts

WEEKLY_ROWS = (
    ("generation", "prev_week", "total"),
    ("daily_mean_generation", "prev_week", "daily_mean"),
    ("capacity_factor", "prev_week", "total"),
    ("settlement", "prev_week", "total"),
)


@dataclass(frozen=True)
class DayBar:
    """일별 발전량 그림 한 묶음(이번 주 · 전주 같은 요일). 값이 None 이면 막대 없이 display 글자만."""

    label: str  # '04.14(월)'
    current: float | None
    current_display: str
    prev: float | None
    prev_display: str


@dataclass(frozen=True)
class WeeklyView:
    title: str  # '2025년 4월 14일~20일 태양광 주간 운영실적 보고'
    tag: str | None
    meta: str
    overview: tuple[tuple[str, str], ...]
    summary: tuple[str, ...]
    compare_rows: tuple[Row, ...]
    smp: str  # SMP 한 줄(증감 없이 이번 주 · 전주 값)
    days: tuple[DayBar, ...]  # 본문 sections 에 daily 가 없으면 빈 묶음
    daily_rows: tuple[Row, ...] | None
    weather: bool  # 일별 표에 일사·강수 칸을 둘지(이 주에 관측값이 하루라도 있을 때)
    facility_rows: tuple[Row, ...] | None
    alerts_line: str
    alert_rows: tuple[Row, ...]
    checks: tuple[tuple[str | None, str], ...]  # □ 확인사항 ○ 항목(이름, 내용)
    notes: tuple[str, ...]


def _md(iso: str) -> str:
    return f"{iso[5:7]}.{iso[8:10]}"


def _week_title(start: str, end: str) -> str:
    """'2025년 4월 14일~20일' · 달이 바뀌면 '2025년 9월 29일~10월 5일'."""
    m1, d1, m2, d2 = int(start[5:7]), int(start[8:10]), int(end[5:7]), int(end[8:10])
    span = f"{m1}월 {d1}일~{d2}일" if m1 == m2 else f"{m1}월 {d1}일~{m2}월 {d2}일"
    return f"{start[:4]}년 {span} 태양광 주간 운영실적 보고"


def _with_unit(n: Mapping[str, Any]) -> str:
    return (
        f"{n['display']} {n['display_unit']}" if n.get("value") is not None and n.get("display_unit") else n["display"]
    )


def _smp_line(body: Mapping[str, Any], b: _Body) -> str:
    smp = body["smp"]
    prev = next((c for c in smp["compare"] if c["to"] == "prev_week"), None)
    text = f"이번 주 {_with_unit(smp['current'])}"
    if prev is not None and prev["value"].get("value") is not None:
        text += f", 전주 {_with_unit(prev['value'])}"
    else:
        text += ", 전주 비교 불가"
        b.note(b.periods["prev_week"]["label"], b.periods["prev_week"].get("reason"))
    return f"{text} ({smp['label']})"


def _days(body: Mapping[str, Any]) -> tuple[DayBar, ...]:
    if "daily" not in body["sections"]["included"]:
        return ()
    return tuple(
        DayBar(f"{_md(d['date'])}({d['weekday']})", d["generation"].get("value"), d["generation"]["display"],
               d["prev_same_weekday"].get("value"), d["prev_same_weekday"]["display"])
        for d in body["daily"]
    )  # fmt: skip


def _has_weather(body: Mapping[str, Any]) -> bool:
    return any(d[k]["status"] == "ok" for d in body["daily"] for k in ("irradiance", "precipitation"))


def _daily_rows(body: Mapping[str, Any], weather: bool) -> tuple[Row, ...] | None:
    if "daily" not in body["sections"]["included"]:
        return None
    rows = []
    for d in body["daily"]:
        cells = (
            f"{_md(d['date'])}({d['weekday']})",
            d["generation"]["display"],
            d["prev_same_weekday"]["display"],
            f"{d['facilities_recorded']} / {d['facilities_expected']}",
        )
        rows.append(Row(cells + ((d["irradiance"]["display"], d["precipitation"]["display"]) if weather else ())))
    return tuple(rows)


def _weekly_checks(body: Mapping[str, Any]) -> tuple[tuple[str | None, str], ...]:
    """□ 확인사항 ○ 항목: 기록 현황 · 발전량 낮은 일자 · 효율 저하일 · 용량 변경(있을 때). 원인은 쓰지 않는다."""
    c = body["checks"]
    parts = [f"발전량 기록 {c['records']['recorded']} / {c['records']['expected']} 설비·일"] if c.get("records") else []
    parts += [
        f"행 누락 {c['missing_rows']['facility_days']} 설비·일",
        f"0 기록 {c['zero_records']['facility_days']} 설비·일",
    ]
    records = ", ".join(parts)
    if c["missing_rows"]["items"]:
        records += (
            " (행 누락: " + ", ".join(f"{_md(x['date'])} {x['facility_id']}" for x in c["missing_rows"]["items"]) + ")"
        )
    items: list[tuple[str | None, str]] = [("기록", records)]
    if c["low_days"]:
        weekday = {d["date"]: d["weekday"] for d in body["daily"]}
        items.append(("발전량 낮은 일자", ", ".join(
            f"{_md(x['date'])}" + (f"({weekday[x['date']]})" if x["date"] in weekday else "") + f" {_with_unit(x['generation'])}"
            for x in c["low_days"])))  # fmt: skip
    items.append((None, c["low_efficiency"]["label"]))
    if c["capacity_changes"]["items"]:
        items.append(("용량 변경", ", ".join(
            f"{x['facility_id']} {_md(x['date'])} {x['from']['display']} → {_with_unit(x['to'])}"
            for x in c["capacity_changes"]["items"])))  # fmt: skip
    return tuple(items)


def weekly_view(body: Mapping[str, Any], author: Author) -> WeeklyView:
    b = _Body(body)
    _, tag = title_parts(body["title"])
    period = body["period"]
    compare_rows = _compare_rows(b, WEEKLY_ROWS)
    smp = _smp_line(body, b)
    weather = _has_weather(body)
    return WeeklyView(
        title=_week_title(period["start"], period["end"]),
        tag=tag,
        meta=_meta(body, author),
        overview=overview(body),
        summary=tuple(body["summary_sentences"]),
        compare_rows=compare_rows,
        smp=smp,
        days=_days(body),
        daily_rows=_daily_rows(body, weather),
        weather=weather,
        facility_rows=_facility_rows(body),
        alerts_line=_alerts_line(body),
        alert_rows=_alert_rows(body),
        checks=_weekly_checks(body),
        notes=_notes(body, b),
    )
