"""월간 본문 조립(P3-D04) — 계약 예시 `monthly_fake`·`monthly_2026_composition_fake`와 같은 구조.

입력 검사·04 행별 대조는 계산에 쓰는 모든 기간(당월·전월·전년 동월·연 누계·전년 동일 누계·13개월 추이)에 대해
본문 계산 전에 돈다. caveat 판정 재료도 이 모든 기간의 행이다(README 42행: 답에 쓴 데이터 기준).
월간은 기상을 표시하지 않는다(기상 caveat·관측소 한계 문구 없음).
"""

from __future__ import annotations

from collections.abc import Sequence

from .aggregate import Totals, smp_index, totals
from .confirm import checks
from .envelope import Request, header, place, verification
from .facilities import FacilityState, first_days, gen_index
from .facility_table import facility_rows
from .inputs import ReportData
from .limits import Usage, calc_files, footnotes, limits, sources
from .monthly import Basis, kpis, make_basis, smp_section
from .monthly_tables import hq_rows, settlement_change, trend_rows
from .period import DATA_START, monthly_comparisons, trend_months
from .reconcile_monthly import aggregate_check_monthly
from .summary import monthly_sentences
from .verify import Scope, input_check, row_check_04
from .weather import weather_index
from .wording import ATTRIBUTION, MONTHLY_DAILY_MEAN_NOTE, MONTHLY_REVIEW_BOX_TITLE

ORDER = ("prev_month", "prev_year_month", "ytd", "prev_year_ytd")


def _common_notes(bases: dict[str, Basis], ids: Sequence[str]) -> list[str]:
    """공통 설비로 비교한 항목마다 '…비교는 공통 설비 N기 기준입니다(… 제외).'"""
    groups: dict[tuple[str, ...], list[str]] = {}
    for key in ("prev_month", "prev_year_month", "prev_year_ytd"):
        b = bases[key]
        if b.available and b.facility_basis == "common":
            groups.setdefault(b.facility_ids, []).append(b.comparison.label)
    notes = []
    for common, labels in groups.items():
        left = "·".join(f for f in ids if f not in common)
        notes.append(f"{'·'.join(labels)} 비교는 공통 설비 {len(common)}기 기준입니다({left} 제외).")
    return notes


def monthly_body(data: ReportData, req: Request, states: Sequence[FacilityState]) -> dict:
    window = req.window
    ids = [s.facility_id for s in states]
    first = {s.facility_id: s.first_day for s in states}
    comps = monthly_comparisons(window)
    trend_windows = [m for m in trend_months(window) if m.start >= DATA_START]
    used = (window, *(c.window for c in comps.values() if c.available), *trend_windows)
    scope = Scope(tuple(ids), first, used, window.end)
    checked = [input_check(data, scope), row_check_04(data, scope)]  # 걸리면 여기서 멈춘다
    index, smp, weather = gen_index(data), smp_index(data), weather_index(data.weather)
    cur = totals(index, smp, states, window)
    ytd = totals(index, smp, states, comps["ytd"].window) if comps["ytd"].available else None
    bases = {
        "prev_month": make_basis(index, smp, states, comps["prev_month"], window),
        "prev_year_month": make_basis(index, smp, states, comps["prev_year_month"], window),
        "ytd": Basis(comps["ytd"], "all", ytd, None),
        "prev_year_ytd": make_basis(index, smp, states, comps["prev_year_ytd"], comps["ytd"].window),
    }
    prev = bases["prev_month"]
    trend, trend_used = trend_rows(index, smp, states, window)
    check_section, items = checks(index, states, cur, [], req.alerts, weather)
    computed: list[Totals] = [cur, *([ytd] if ytd else []), *trend_used]
    computed += [t for b in bases.values() for t in (b.current, b.previous) if t is not None]
    used_rows = {(r.facility_id, r.day): r for t in computed for r in t.rows}
    data_start = min(first_days(data).values())
    usage = Usage(
        window=window,
        used_rows=tuple(used_rows.values()),
        zero_or_missing=any(t.missing or t.zero for t in computed),
        first_days=first,
        data_start=data_start,
        weather_shown=False,
        irradiance_shown=False,
    )
    files = calc_files(data, False)
    late = {f: d for f, d in first.items() if d > data_start}
    body = {
        **header(req, states, files),
        "title": f"{place(states)} 태양광 월간 운영실적 — {window.start.year}년 {window.start.month}월",
        "comparisons": [bases[k].entry(show_common=k != "ytd") for k in ORDER],
        "summary_sentences": monthly_sentences(window, cur, bases, items, late),
        "kpis": kpis(cur, ytd, bases, smp, check_section["alerts"]["by_level"]),
        "daily": None,
        "facility_table": facility_rows(
            index, states, window, prev.comparison.window if prev.available else None, "전월"
        ),
        "hq_table": hq_rows(states, cur, prev, ytd, bases["ytd"].reason),
        "trend_13m": trend,
        "settlement_change": settlement_change(index, smp, states, window, prev, bases["prev_year_month"]),
        "smp": smp_section(smp, window, prev),
        "checks": check_section,
        "limits": limits(usage, []),
        "footnotes": [*footnotes([MONTHLY_DAILY_MEAN_NOTE], False), *_common_notes(bases, ids)],
        "sources": sources(data, False, ATTRIBUTION),
        "verification": [],
        "review_box": {"print_only": True, "title": MONTHLY_REVIEW_BOX_TITLE},
    }
    missing = Scope(tuple(ids), first, (window,), window.end).missing(data)
    body["verification"] = verification(checked, aggregate_check_monthly(body, data, missing), data, req, files)
    return body
