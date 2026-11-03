"""`build_report_body` — be가 부르는 진입점(BE 전달 자료 2-2절). 계약 v1.0 본문 JSON을 만든다.

흐름: 요청 검사(기간·공개 상한·절·설비) → 제공 자료를 **보고서 종료일로 자름** → 입력 검사·04 행별 대조 →
주간/월간 칸 계산 → 머리·근거·한계 조립 → 집계 연결 검사. 걸리면 `ReportCheckFailed`로 본문 없이 멈춘다.
질문 경로(규칙 해석기·LLM)를 거치지 않는다. 채점 도구·선언은 바꾸지 않는다.

시그니처는 2-2절 제안에 `alerts`(알림 출처와 알림-날짜 행)를 더했다. DB는 호출 쪽이 읽어 넘긴다(순수 함수 유지).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from pathlib import Path

from .aggregate import smp_index, totals
from .alerts import AlertSnapshot
from .confirm import checks
from .envelope import KST, TEMPLATE_VERSION, Request, header, place, verification
from .errors import ReportRequestError
from .facilities import first_days, gen_index, report_facilities
from .facility_table import facility_rows
from .inputs import ReportData, load_report_data
from .limits import Usage, calc_files, footnotes, limits, sources
from .monthly_body import monthly_body
from .period import DATA_END, Window, check_reportable, monthly_window, prev_week, weekly_window
from .reconcile import aggregate_check
from .summary import weekly_sentences
from .verify import Scope, input_check, row_check_04
from .weather import irradiance_status, partial_weather_days, weather_index
from .weekly import daily_rows, kpis, low_days, smp_section, week_compare
from .wording import ATTRIBUTION, LOW_DAYS_NOTE, REVIEW_BOX_TITLE

OPTIONAL_SECTIONS = ("daily", "facility")
APPLICABLE = {"weekly": ("daily", "facility"), "monthly": ("facility",)}  # 월간에는 일별실적 절이 없다
WINDOWS = {"weekly": weekly_window, "monthly": monthly_window}


def _as_date(value: date | str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ReportRequestError("period_invalid", f"날짜 형식이 아닙니다: {value!r}") from exc


def _data_until(mode: str, as_of: date | str | None) -> date:
    if mode == "normal":
        return DATA_END
    if mode == "replay":
        if as_of is None:
            raise ValueError("리플레이 모드는 as_of(가상 기준일)가 필요하다")
        return _as_date(as_of) - timedelta(days=1)  # 공개 상한 = 기준일 - 1(replay.clock)
    raise ValueError(f"mode는 normal|replay: {mode!r}")


def _sections(kind: str, requested: Sequence[str]) -> list[str]:
    """끌 수 있는 절만 받는다. 월간에 `daily`가 오면 해당 없는 절이라 뺀다(be 기본값이 두 절을 함께 보낸다)."""
    bad = [s for s in requested if s not in OPTIONAL_SECTIONS]
    if bad:
        raise ReportRequestError("section_invalid", f"끌 수 있는 절은 {list(OPTIONAL_SECTIONS)}뿐입니다: {bad}")
    return [s for s in APPLICABLE[kind] if s in set(requested)]


def build_report_body(
    kind: str,
    period_start: date | str,
    facility_ids: Sequence[str] | None = None,
    sections: Sequence[str] = OPTIONAL_SECTIONS,
    mode: str = "normal",
    as_of: date | str | None = None,
    *,
    alerts: AlertSnapshot,
    generated_at: datetime | None = None,
    data_dir: Path | None = None,
    template_version: str = TEMPLATE_VERSION,
) -> dict:
    if kind not in WINDOWS:
        raise ReportRequestError("period_invalid", f"보고서 종류는 weekly|monthly: {kind!r}")
    if (mode == "replay") != (alerts.source == "replay"):
        raise ValueError("알림 출처가 모드와 다르다(리플레이 = replay, 비상 경로 = monitoring)")
    window = WINDOWS[kind](_as_date(period_start))
    data_until = _data_until(mode, as_of)
    check_reportable(window, data_until)
    req = Request(
        kind=kind,
        window=window,
        chosen=_sections(kind, sections),
        applicable=APPLICABLE[kind],
        mode=mode,
        data_until=data_until,
        alerts=alerts,
        generated_at=(generated_at or datetime.now(KST)).isoformat(timespec="seconds"),
        template_version=template_version,
    )
    data = load_report_data(data_dir).cut(window.end)
    if data.until != window.end:
        raise ValueError("본문은 종료일로 자른 자료만 받는다")
    states = report_facilities(data, facility_ids)
    return (weekly_body if kind == "weekly" else monthly_body)(data, req, states)


def _irradiance_note(weather, window: Window) -> str | None:
    """일사를 못 보인 날의 사유 한 문장. 기간 전체인지 일부인지 나눠 쓴다(있는 날까지 없다고 쓰지 않는다)."""
    statuses = [irradiance_status(weather.get(d), d) for d in window.dates()]
    notes = []
    for status, text in (("not_provided", "기상 자료가 제공되지 않아"), ("before_observation", "관측 전이라")):
        if status in statuses:
            scope = "이 기간은" if all(s == status for s in statuses) else "이 기간 중 일부 날짜는"
            what = "기상을" if status == "not_provided" else "일사를"
            notes.append(f"{scope} {text} {what} 표시하지 않았습니다.")
    return notes[0] if notes else None


def weekly_body(data: ReportData, req: Request, states) -> dict:
    """종료일로 자른 `data`만으로 주간 본문을 만든다."""
    window = req.window
    ids = [s.facility_id for s in states]
    first = {s.facility_id: s.first_day for s in states}
    comparison = prev_week(window)
    used = (window, comparison.window) if comparison.available else (window,)
    scope = Scope(tuple(ids), first, used, window.end)
    checked = [input_check(data, scope), row_check_04(data, scope)]  # 걸리면 여기서 멈춘다
    index, smp, weather = gen_index(data), smp_index(data), weather_index(data.weather)
    cur = totals(index, smp, states, window)
    wc = week_compare(index, smp, states, comparison)
    lows = low_days(cur)
    check_section, items = checks(index, states, cur, lows, req.alerts, weather)
    weather_shown = "daily" in req.chosen
    partial = partial_weather_days(weather, window.dates()) if weather_shown else []
    previous = wc.previous
    usage = Usage(
        window=window,
        used_rows=cur.rows + (previous.rows if previous else ()),
        zero_or_missing=bool(cur.missing or cur.zero or (previous and (previous.missing or previous.zero))),
        first_days=first,
        data_start=min(first_days(data).values()),
        weather_shown=weather_shown,
        irradiance_shown=weather_shown,
    )
    files = calc_files(data, weather_shown)
    note = _irradiance_note(weather, window) if weather_shown else None
    title = f"{place(states)} 태양광 주간 운영보고서 — {window.start:%Y.%m.%d}(월)~{window.end:%m.%d}(일)"
    body = {
        **header(req, states, files),
        "title": title,
        "comparisons": [wc.entry()],
        "summary_sentences": weekly_sentences(window, cur.generation_kwh, cur.settlement_won, wc, items, note),
        "kpis": kpis(cur, wc, check_section["alerts"]["by_level"]),
        "daily": daily_rows(index, states, cur, weather, lows),
        "facility_table": facility_rows(index, states, window, wc.comparison.window if wc.available else None, "전주"),
        "hq_table": None,
        "trend_13m": None,
        "settlement_change": None,
        "smp": smp_section(smp, window, wc),
        "checks": check_section,
        "limits": limits(usage, partial),
        "footnotes": footnotes([LOW_DAYS_NOTE], bool(partial)),
        "sources": sources(data, weather_shown, ATTRIBUTION),
        "verification": [],
        "review_box": {"print_only": True, "title": REVIEW_BOX_TITLE},
    }
    compare = (wc.comparison.window, wc.current.facility_ids) if wc.available and wc.current else None
    current_missing = Scope(tuple(ids), first, (window,), window.end).missing(data)
    body["verification"] = verification(
        checked, aggregate_check(body, data, window, compare, current_missing), data, req, files
    )
    return body
