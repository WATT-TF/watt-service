"""집계 연결 검사(aggregate_check) — 본문 숫자가 행 단위 계산의 합과 이어지는지 확인한다(v2.1 2-2절).

본문을 만든 코드(`aggregate`·`facilities`)를 쓰지 않고, 잘라 둔 01·03 행에서 `Decimal`로 다시 더해 본문 값과 맞춘다.
본문 값은 float이라 정확히 같음 대신 차이로 판정한다: 금액은 |차이| < 0.01원(v2.1 결정), 발전량은 < 0.01 kWh,
이용률·SMP 평균은 < 0.000001. 행 수는 정확히 같아야 한다.

맞추는 것: 요약 지표(발전량·일평균·이용률·추정 정산액·행 누락) ↔ 행 합계, 설비별 표 ↔ 설비 합계와 그 합,
일별 표 ↔ 날짜 합계, 비교 칸(이번·비교 기간 값) ↔ 공통 설비 행 합계, SMP 주 평균 ↔ 날짜별 단순평균.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from .errors import ReportCheckFailed
from .inputs import GenRecord, ReportData
from .period import Window

ZERO = Decimal(0)
TOLERANCE = {"원": Decimal("0.01"), "kWh": Decimal("0.01"), "ratio": Decimal("0.000001")}
LABEL = "집계 연결 검사(행·설비·본문 합계, 차이 0.01원 미만)"


@dataclass
class Ledger:
    """맞춘 항목 수와 단위별 최대 차이."""

    checked: int = 0
    max_won: Decimal = ZERO
    max_kwh: Decimal = ZERO

    def match(self, item: str, expected: Decimal | None, actual: float | None, unit: str, scale: int = 1) -> None:
        """`actual`(본문 값)에 `scale`을 곱해 `expected`(행 합계)와 비교한다."""
        self.checked += 1
        if expected is None or actual is None:
            if expected is None and actual is None:
                return
            raise ReportCheckFailed("aggregate_check", "aggregate_mismatch", {"item": item, "expected": _s(expected)})
        diff = abs(Decimal(repr(actual)) * scale - expected)
        if diff >= TOLERANCE[unit]:
            raise ReportCheckFailed(
                "aggregate_check",
                "aggregate_mismatch",
                {"item": item, "expected": _s(expected), "actual": repr(actual), "diff": float(diff)},
            )
        if unit == "원":
            self.max_won = max(self.max_won, diff)
        elif unit == "kWh":
            self.max_kwh = max(self.max_kwh, diff)

    def count(self, item: str, expected: int, actual: int) -> None:
        self.checked += 1
        if expected != actual:
            raise ReportCheckFailed(
                "aggregate_check", "aggregate_mismatch", {"item": item, "expected": expected, "actual": actual}
            )


def _s(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _value(num: dict | None) -> float | None:
    return None if num is None else num["value"]


def aggregate_check(
    body: dict,
    data: ReportData,
    window: Window,
    compare: tuple[Window, Sequence[str]] | None,
    expected_missing: int,
) -> dict:
    """`compare`: (비교 기간, 비교에 쓴 설비) — 비교할 수 없으면 None. `expected_missing`: 입력 검사가 센 누락."""
    smp = {r.day: r.daytime_mean for r in data.smp}
    ids = tuple(body["facilities"]["ids"])

    def rows(facility_ids: Sequence[str], w: Window) -> list[GenRecord]:
        return [r for r in data.generation if r.facility_id in facility_ids and w.contains(r.day)]

    def gen(rs: Sequence[GenRecord]) -> Decimal:
        return sum((r.kwh or ZERO for r in rs), ZERO)

    def money(rs: Sequence[GenRecord]) -> Decimal:
        return sum(((r.kwh or ZERO) * smp[r.day] for r in rs), ZERO)  # type: ignore[operator]

    cur = rows(ids, window)
    ledger = Ledger()
    kpi = {k["key"]: k for k in body["kpis"]}
    ledger.match("kpis.generation", gen(cur), _value(kpi["generation"]["value"]), "kWh", 1000)
    ledger.match("kpis.settlement", money(cur), _value(kpi["settlement"]["value"]), "원")
    days = sorted({r.day for r in cur})
    mean = gen(cur) / len(days) if days else None
    ledger.match("kpis.daily_mean_generation", mean, _value(kpi["daily_mean_generation"]["value"]), "kWh", 1000)
    util = [r.utilization for r in cur if r.utilization is not None]
    cf = sum(util, ZERO) / len(util) * 100 if util else None
    ledger.match("kpis.capacity_factor", cf, _value(kpi["capacity_factor"]["value"]), "ratio")
    ledger.count("kpis.missing_rows", expected_missing, _value(kpi["missing_rows"]["value"]))
    ledger.count("checks.missing_rows", expected_missing, body["checks"]["missing_rows"]["facility_days"])
    records = body["checks"]["records"]
    ledger.count(
        "checks.records.recorded", sum(r["days_recorded"] for r in body["facility_table"]), records["recorded"]
    )
    ledger.count(
        "checks.records.expected", sum(r["days_expected"] for r in body["facility_table"]), records["expected"]
    )

    table = {row["facility_id"]: row for row in body["facility_table"]}
    ledger.count("facility_table.ids", len(ids), len(table))
    for facility_id in ids:
        ledger.match(
            f"facility_table.{facility_id}.generation",
            gen(rows((facility_id,), window)),
            _value(table[facility_id]["generation"]),
            "kWh",
            1000,
        )
    table_sum = sum((Decimal(repr(_value(r["generation"]))) for r in table.values()), ZERO)
    ledger.match("facility_table.sum", gen(cur), float(table_sum), "kWh", 1000)
    ledger.count("facility_table.missing_days", expected_missing, sum(r["missing_days"] for r in table.values()))

    for row in body["daily"] or []:
        day_rows = [r for r in cur if r.day.isoformat() == row["date"]]
        ledger.match(
            f"daily.{row['date']}", gen(day_rows) if day_rows else None, _value(row["generation"]), "kWh", 1000
        )

    smp_mean = sum((smp[d] for d in window.dates()), ZERO) / window.days  # type: ignore[misc]
    ledger.match("smp.current", smp_mean, _value(body["smp"]["current"]), "ratio")

    if compare is not None:
        prev_window, common = compare
        now, before = rows(common, window), rows(common, prev_window)
        for key, expect_now, expect_before, unit, scale in (
            ("generation", gen(now), gen(before), "kWh", 1000),
            ("settlement", money(now), money(before), "원", 1),
        ):
            c = kpi[key]["compare"][0]
            ledger.match(f"kpis.{key}.compare.current", expect_now, _value(c["current"]), unit, scale)
            ledger.match(f"kpis.{key}.compare.value", expect_before, _value(c["value"]), unit, scale)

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
