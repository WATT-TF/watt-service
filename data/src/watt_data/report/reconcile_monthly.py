"""월간 집계 연결 검사 — 본문 숫자를 잘라 둔 01·03 행에서 `Decimal`로 다시 더해 맞춘다(v2.1 2-2절).

본문을 만든 코드(`aggregate`·`monthly`·`monthly_tables`)를 쓰지 않는다. 비교 기간과 비교에 쓴 설비는 본문이 적은 값
(`comparisons[].start·end·common_facility_ids`)을 그대로 읽고, 그 기간·설비의 행 합계가 본문 숫자와 같은지 본다.
판정 기준은 주간과 같다(`reconcile.Ledger`: 금액 < 0.01원, 발전량 < 0.01 kWh, 비율 < 0.000001).

맞추는 것: 요약 지표(월·연 누계 발전량, 이용률, 추정 정산액, SMP 월평균, 각 비교 칸), 설비별 표, 본부별 표(발전량·전월·연 누계),
13개월 추이(달마다 발전량·추정 정산액), 추정 정산액 변화 표(당월·전월·전년 동월), 행 누락 수.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal

from .inputs import GenRecord, ReportData
from .period import Window
from .reconcile import LABEL, ZERO, Ledger

D = date.fromisoformat


def _value(num: dict | None) -> float | None:
    return None if num is None else num["value"]


def aggregate_check_monthly(body: dict, data: ReportData, expected_missing: int) -> dict:
    smp = {r.day: r.daytime_mean for r in data.smp}
    ids = tuple(body["facilities"]["ids"])
    window = Window(D(body["period"]["start"]), D(body["period"]["end"]))
    first: dict[str, date] = {}
    for r in data.generation:
        first[r.facility_id] = min(first.get(r.facility_id, r.day), r.day)

    def rows(facility_ids: Iterable[str], w: Window) -> list[GenRecord]:
        wanted = set(facility_ids)
        return [r for r in data.generation if r.facility_id in wanted and w.contains(r.day)]

    def gen(rs: Sequence[GenRecord]) -> Decimal:
        return sum((r.kwh or ZERO for r in rs), ZERO)

    def money(rs: Sequence[GenRecord]) -> Decimal:
        return sum(((r.kwh or ZERO) * smp[r.day] for r in rs), ZERO)  # type: ignore[operator]

    def daily_mean(rs: Sequence[GenRecord]) -> Decimal | None:
        days = {r.day for r in rs}
        return gen(rs) / len(days) if days else None

    def smp_mean(w: Window) -> Decimal:
        return sum((smp[d] for d in w.dates()), ZERO) / w.days  # type: ignore[misc]

    comps = {
        c["key"]: (Window(D(c["start"]), D(c["end"])), tuple(c["common_facility_ids"] or ids))
        for c in body["comparisons"]
        if c["available"]
    }
    ledger = Ledger()
    kpi = {k["key"]: k for k in body["kpis"]}
    cur = rows(ids, window)
    ledger.match("kpis.generation", gen(cur), _value(kpi["generation"]["value"]), "kWh", 1000)
    ledger.match("kpis.settlement", money(cur), _value(kpi["settlement"]["value"]), "원")
    util = [r.utilization for r in cur if r.utilization is not None]
    cf = sum(util, ZERO) / len(util) * 100 if util else None
    ledger.match("kpis.capacity_factor", cf, _value(kpi["capacity_factor"]["value"]), "ratio")
    ledger.match("kpis.smp_daytime_mean", smp_mean(window), _value(kpi["smp_daytime_mean"]["value"]), "ratio")
    ytd = rows(ids, comps["ytd"][0]) if "ytd" in comps else None
    ledger.match("kpis.ytd_generation", gen(ytd) if ytd else None, _value(kpi["ytd_generation"]["value"]), "kWh", 1000)

    for key, current_window in (("generation", window), ("ytd_generation", comps.get("ytd", (window,))[0])):
        for c in kpi[key]["compare"]:
            if c["to"] not in comps:
                continue
            prev_window, common = comps[c["to"]]
            now, before = rows(common, current_window), rows(common, prev_window)
            pick = gen if c["basis"] == "total" else daily_mean
            ledger.match(f"kpis.{key}.{c['to']}.{c['basis']}.current", pick(now), _value(c["current"]), "kWh", 1000)
            ledger.match(f"kpis.{key}.{c['to']}.{c['basis']}.value", pick(before), _value(c["value"]), "kWh", 1000)
    if "prev_month" in comps:
        prev_window, common = comps["prev_month"]
        c = kpi["settlement"]["compare"][0]
        ledger.match("kpis.settlement.prev_month.current", money(rows(common, window)), _value(c["current"]), "원")
        ledger.match("kpis.settlement.prev_month.value", money(rows(common, prev_window)), _value(c["value"]), "원")

    table = {r["facility_id"]: r for r in body["facility_table"]}
    ledger.count("facility_table.ids", len(ids), len(table))
    for f in ids:
        ledger.match(f"facility_table.{f}", gen(rows((f,), window)), _value(table[f]["generation"]), "kWh", 1000)
    ledger.count("facility_table.missing_days", expected_missing, sum(r["missing_days"] for r in table.values()))
    ledger.count("checks.missing_rows", expected_missing, body["checks"]["missing_rows"]["facility_days"])

    for hq in body["hq_table"]:
        ledger.match(f"hq.{hq['hq']}", gen(rows(hq["facility_ids"], window)), _value(hq["generation"]), "kWh", 1000)
        if ytd is not None:
            ledger.match(
                f"hq.{hq['hq']}.ytd",
                gen(rows(hq["facility_ids"], comps["ytd"][0])),
                _value(hq["ytd_generation"]),
                "kWh",
                1000,
            )
        if "prev_month" in comps and hq["prev_generation"]["value"] is not None:
            common = hq["compare_facility_ids"] or hq["facility_ids"]
            ledger.match(
                f"hq.{hq['hq']}.prev",
                gen(rows(common, comps["prev_month"][0])),
                _value(hq["prev_generation"]),
                "kWh",
                1000,
            )
    hq_sum = sum((Decimal(repr(_value(h["generation"]))) for h in body["hq_table"]), ZERO)
    ledger.match("hq.sum", gen(cur), float(hq_sum), "kWh", 1000)

    for month in body["trend_13m"]:
        if not month["available"]:
            continue
        start = D(f"{month['month']}-01")
        mw = Window(start, _month_end(start))
        members = [f for f in ids if first.get(f, mw.end) <= mw.end]
        ledger.count(f"trend.{month['month']}.count", len(members), month["facility_count"])
        ledger.match(f"trend.{month['month']}", gen(rows(members, mw)), _value(month["generation"]), "kWh", 1000)
        ledger.match(f"trend.{month['month']}.settlement", money(rows(members, mw)), _value(month["settlement"]), "원")

    sc = body["settlement_change"]
    sets = {
        "current": (window, sc["facility_ids"]),
        "prev_month": (comps.get("prev_month", (None,))[0], sc["facility_ids"]),
    }
    if "prev_year_month" in comps:
        sets["prev_year_month"] = comps["prev_year_month"]
    for row in sc["rows"]:
        w, facility_ids = sets.get(row["key"], (None, None))
        if w is None or row["settlement"]["value"] is None:
            continue
        ledger.match(f"settlement_change.{row['key']}", money(rows(facility_ids, w)), _value(row["settlement"]), "원")
        ledger.match(
            f"settlement_change.{row['key']}.generation",
            gen(rows(facility_ids, w)),
            _value(row["generation"]),
            "kWh",
            1000,
        )
    ledger.match("smp.current", smp_mean(window), _value(body["smp"]["current"]), "ratio")
    return {
        "check": "aggregate_check",
        "label": LABEL,
        "result": "pass",
        "detail": {
            "checked": ledger.checked,
            "max_abs_diff_won": float(ledger.max_won),
            "max_abs_diff_kwh": float(ledger.max_kwh),
        },
    }


def _month_end(start: date) -> date:
    following = date(start.year + start.month // 12, start.month % 12 + 1, 1)
    return date.fromordinal(following.toordinal() - 1)
