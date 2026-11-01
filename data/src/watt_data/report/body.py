"""`build_report_body` — be가 부르는 진입점(BE 전달 자료 2-2절). 계약 v1.0 본문 JSON을 만든다.

흐름: 요청 검사(기간·공개 상한·절·설비) → 제공 자료를 **보고서 종료일로 자름** → 주간 칸 계산 → 머리·근거·한계 조립.
질문 경로(규칙 해석기·LLM)를 거치지 않는다. 채점 도구·선언은 바꾸지 않는다.

시그니처는 2-2절 제안에 `alerts`(알림 출처와 알림-날짜 행)를 더했다. DB는 호출 쪽이 읽어 넘긴다(순수 함수 유지).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .aggregate import smp_index, totals
from .alerts import AlertSnapshot
from .confirm import checks
from .errors import ReportRequestError
from .facilities import first_days, gen_index, report_facilities
from .inputs import ReportData, load_report_data
from .limits import Usage, calc_files, footnotes, limits, sources
from .period import DATA_END, Window, check_reportable, prev_week, weekly_window
from .summary import weekly_sentences
from .weather import irradiance_status, partial_weather_days, weather_index
from .weekly import daily_rows, facility_rows, kpis, low_days, smp_section, week_compare
from .wording import ATTRIBUTION, LOW_DAYS_NOTE, REVIEW_BOX_TITLE

SCHEMA_VERSION = "1.0"
CALC_VERSION = "report-calc-1.0"
TEMPLATE_VERSION = "report-tpl-0.1"
OPTIONAL_SECTIONS = ("daily", "facility")
ALWAYS = ["summary", "header_basis", "checks", "basis_detail", "limits", "sources"]
KST = timezone(timedelta(hours=9))


def report_key(kind: str, period_start: str, facility_ids, sections, files: dict, alerts: dict, versions: dict) -> str:
    """자동 보고서 고유 키(정렬 JSON의 sha256). 계약 `validate_examples.py`의 `report_key()`와 같은 항목·방식."""
    key = {
        "report_kind": kind,
        "period_start": period_start,
        "facility_ids": sorted(set(facility_ids)),
        "sections": sorted(set(sections)),
        "calc_file_sha256": dict(sorted(files.items())),
        "alert_load_id": alerts["load_id"],
        "replay_generation": alerts["replay_generation"],
        "versions": {k: versions[k] for k in ("calc", "alert_rule", "body_schema")},
    }
    canon = json.dumps(key, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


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


def _sections(requested: Sequence[str], applicable: Sequence[str]) -> list[str]:
    bad = [s for s in requested if s not in applicable]
    if bad:
        raise ReportRequestError("section_invalid", f"끌 수 있는 절은 {list(applicable)}뿐입니다: {bad}")
    return [s for s in applicable if s in set(requested)]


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
    if kind == "monthly":
        raise NotImplementedError("월간 본문은 아직 없다(다음 작업에서 더한다)")
    if kind != "weekly":
        raise ReportRequestError("period_invalid", f"보고서 종류는 weekly|monthly: {kind!r}")
    if (mode == "replay") != (alerts.source == "replay"):
        raise ValueError("알림 출처가 모드와 다르다(리플레이 = replay, 비상 경로 = monitoring)")
    window = weekly_window(_as_date(period_start))
    data_until = _data_until(mode, as_of)
    check_reportable(window, data_until)
    chosen = _sections(sections, OPTIONAL_SECTIONS)
    data = load_report_data(data_dir).cut(window.end)
    made_at = (generated_at or datetime.now(KST)).isoformat(timespec="seconds")
    return weekly_body(data, window, facility_ids, chosen, mode, data_until, alerts, made_at, template_version)


def _title(window: Window, hqs: set[str]) -> str:
    place = "·".join(h for h in ("보령", "신보령") if h in hqs)
    return (
        f"{place} 태양광 주간 운영보고서 — {window.start.strftime('%Y.%m.%d')}(월)~{window.end.strftime('%m.%d')}(일)"
    )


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


def _verification(window: Window, data: ReportData) -> list[dict]:
    """검증 3단계는 checks 단계(오후 작업)에서 채운다. 돌리지 않은 검사는 not_run으로 둔다."""
    pending = {"reason": "검증 단계 연결 전"}
    return [
        {
            "check": "input_check",
            "label": "입력 검사(중복·SMP 값·결합키·행 수)",
            "result": "not_run",
            "detail": pending,
        },
        {
            "check": "row_check_04",
            "label": "04 행별 대조(짝수 반올림 정확 일치)",
            "result": "not_run",
            "detail": pending,
        },
        {
            "check": "aggregate_check",
            "label": "집계 연결 검사(행·설비·본문 합계, 차이 0.01원 미만)",
            "result": "not_run",
            "detail": pending,
        },
        {"check": "csv_hash", "label": "제공 CSV 해시 대조", "result": "not_run", "detail": pending},
        {
            "check": "future_data_block",
            "label": "미래 자료 차단",
            "result": "pass" if data.until == window.end else "fail",
            "detail": {"cut_at": data.until.isoformat() if data.until else None},
        },
        {
            "check": "duplicate_key",
            "label": "동시 생성 중복(고유 키)",
            "result": "not_run",
            "detail": {"reason": "be 저장 단계에서 판정"},
        },
    ]


def weekly_body(
    data: ReportData,
    window: Window,
    facility_ids: Sequence[str] | None,
    chosen: list[str],
    mode: str,
    data_until: date,
    alerts: AlertSnapshot,
    generated_at: str,
    template_version: str,
) -> dict:
    """종료일로 자른 `data`만으로 주간 본문을 만든다."""
    if data.until != window.end:
        raise ValueError("주간 본문은 종료일로 자른 자료만 받는다")
    states = report_facilities(data, facility_ids)
    ids = [s.facility_id for s in states]
    index, smp, weather = gen_index(data), smp_index(data), weather_index(data.weather)
    cur = totals(index, smp, states, window)
    wc = week_compare(index, smp, states, prev_week(window))
    lows = low_days(cur)
    check_section, items = checks(index, states, cur, lows, alerts, weather)
    weather_shown = "daily" in chosen
    partial = partial_weather_days(weather, window.dates()) if weather_shown else []
    previous = wc.previous
    usage = Usage(
        window=window,
        used_rows=cur.rows + (previous.rows if previous else ()),
        zero_or_missing=bool(cur.missing or cur.zero or (previous and (previous.missing or previous.zero))),
        first_days={s.facility_id: s.first_day for s in states},
        data_start=min(first_days(data).values()),
        weather_shown=weather_shown,
        irradiance_shown=weather_shown,
    )
    files = calc_files(data, weather_shown)
    alert_basis = alerts.basis()
    versions = {
        "calc": CALC_VERSION,
        "alert_rule": alerts.rule_version,
        "body_schema": SCHEMA_VERSION,
        "template": template_version,
    }
    start = window.start.isoformat()
    note = _irradiance_note(weather, window) if weather_shown else None
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "weekly",
        "title": _title(window, {s.hq for s in states}),
        "period": {"start": start, "end": window.end.isoformat(), "days": window.days},
        "comparisons": [wc.entry()],
        "facilities": {
            "rule": "first_record_on_or_before_end",
            "ids": ids,
            "count": len(ids),
            "label": f"{len(ids)}기(종료일까지 기록 확인)",
        },
        "sections": {
            "included": chosen,
            "excluded": [s for s in OPTIONAL_SECTIONS if s not in chosen],
            "always": list(ALWAYS),
        },
        "basis": {
            "mode": mode,
            "data_until": data_until.isoformat(),
            "generated_at": generated_at,
            "calc_files": files,
            "alerts": alert_basis,
            "versions": versions,
            "report_key": report_key("weekly", start, ids, chosen, files, alert_basis, versions),
        },
        "summary_sentences": weekly_sentences(window, cur.generation_kwh, cur.settlement_won, wc, items, note),
        "kpis": kpis(cur, wc, check_section["alerts"]["by_level"]),
        "daily": daily_rows(index, states, cur, weather, lows),
        "facility_table": facility_rows(index, states, window, wc),
        "hq_table": None,
        "trend_13m": None,
        "settlement_change": None,
        "smp": smp_section(smp, window, wc),
        "checks": check_section,
        "limits": limits(usage, partial),
        "footnotes": footnotes([LOW_DAYS_NOTE], bool(partial)),
        "sources": sources(data, weather_shown, ATTRIBUTION),
        "verification": _verification(window, data),
        "review_box": {"print_only": True, "title": REVIEW_BOX_TITLE},
    }
