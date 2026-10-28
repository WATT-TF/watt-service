"""Pure, deterministic calculations over the supplied WATTT CSV datasets."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .csv_io import column, date_filter, number, read_csv

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "docs" / "기획서" / "2중간 개요"


class _FrozenDict(dict):
    def _blocked(self, *args, **kwargs):
        raise TypeError("immutable calculation result")

    __setitem__ = __delitem__ = clear = pop = popitem = setdefault = update = _blocked


class _FrozenList(list):
    def _blocked(self, *args, **kwargs):
        raise TypeError("immutable calculation result")

    __setitem__ = __delitem__ = __iadd__ = __imul__ = append = clear = extend = insert = pop = remove = reverse = (
        sort
    ) = _blocked


def _freeze(value: Any) -> Any:
    """Recursively freeze calculator output at the authority boundary."""
    if isinstance(value, Mapping):
        return _FrozenDict({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return _FrozenList(_freeze(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, set):
        return frozenset(_freeze(item) for item in value)
    return value


@dataclass(frozen=True)
class CalculationResult:
    """Authoritative, recursively immutable result of a deterministic calculation.

    Consumers may derive documents from this object, but cannot alter its
    figures, evidence, caveats, status, or provenance in place.
    """

    value: Any
    figures: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    data_caveats: list[str] = field(default_factory=list)
    status: str = "answered"
    provenance: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", _freeze(self.value))
        object.__setattr__(self, "figures", _freeze(self.figures))
        object.__setattr__(self, "evidence", _freeze(self.evidence))
        object.__setattr__(self, "data_caveats", _freeze(self.data_caveats))
        provenance = self.provenance or {
            "calculation_rule_version": "wattt-seed2-v1",
            "input_provenance": "allowed_00_to_04_csv_and_data_dictionary",
        }
        object.__setattr__(self, "provenance", _freeze(provenance))


def _rows(data):
    return read_csv(data) if isinstance(data, (str, Path)) else [dict(row) for row in data]


def _key(rows, *names, index=None):
    return column(rows, *names, index=index)


def _filtered(data, start=None, end=None, facilities=None):
    rows = _rows(data)
    dk = _key(rows, "date", "일자", "날짜", index=4)
    fk = _key(rows, "facility_id", "설비ID", "발전설비ID", index=0)
    rows = date_filter(rows, dk, start, end)
    if facilities:
        rows = [r for r in rows if r.get(fk) in set(facilities)]
    return rows, dk, fk


# Unit-correction columns are chosen by explicit name, never by "first column containing 원본":
# the supplied 01 CSV has 발전설비명_원본 (a facility name) before 발전량_원본_kWh (the raw value).
_UNIT_FLAG_COLUMNS = {"단위보정", "unitcorrection", "unit_correction"}
_RAW_GENERATION_COLUMNS = {
    "발전량_원본_kwh",
    "generation_original_kwh",
    "original_generation_kwh",
    "generation_raw_kwh",
}


def _generation_setup(rows):
    gk = _key(rows, "generation_kwh", "발전량_kWh", "발전량", index=6)
    columns = list(rows[0])
    ck = next((k for k in columns if k.casefold() in _UNIT_FLAG_COLUMNS), None)
    ok = next((k for k in columns if k.casefold() in _RAW_GENERATION_COLUMNS), None)
    return gk, ck, ok


def _gen(row, gk, ck=None, ok=None):
    """Generation in kWh for one row.

    Rows flagged for the 2025H1 unit correction (단위보정 starting with Y):
    - with a raw-value column: the supplied CSV already stores corrected kWh and keeps the raw
      value (x1000). Return the value as is when raw == value x 1000; divide only when raw == value
      (flagged but not yet corrected). Any other relation, or a blank raw value, is ambiguous and
      raises ValueError instead of guessing.
    - without a raw-value column: existing fixture contract, the value is still in Wh and is divided.
    """
    result = number(row, gk)
    if result is None:
        return None
    if not (ck and str(row.get(ck, "")).strip().upper().startswith("Y")):
        return result
    if ok is None:
        return result / 1000
    original = number(row, ok)
    if original is not None and math.isclose(original, result * 1000, rel_tol=1e-9, abs_tol=1e-9):
        return result
    if original is not None and math.isclose(original, result, rel_tol=1e-9, abs_tol=1e-9):
        return result / 1000
    raise ValueError(f"단위보정 Y 행의 {gk}·{ok} 관계로 보정 여부를 판단할 수 없음: {row.get(gk)!r}, {row.get(ok)!r}")


def _evidence(source, rows, dk, *used):
    names = {
        "generation": "01_보령태양광_발전량_일별.csv",
        "weather": "02_보령ASOS_일별집계.csv",
        "smp": "03_SMP_육지_일별집계_시간별포함.csv",
    }
    return [
        {
            "source_file": names.get(source, source),
            "filter": f"{dk} inclusive range",
            "used_columns": [dk, *used],
            "row_count": len(rows),
        }
    ]


def _caveats(rows, dk, generation=False, utilization=False, settlement=False, facilities=None):
    dates = [str(r.get(dk, "")) for r in rows]
    result = []
    if generation and any("2025-01-01" <= d <= "2025-06-30" for d in dates):
        result.append("UNIT_CORRECTED_2025H1")
    if utilization:
        result.append("CAPACITY_FACTOR_SIMPLE")
    if settlement:
        result.append("ESTIMATED_SETTLEMENT")
    if facilities and any(str(f).endswith(("06", "07")) for f in facilities):
        result.append("SHORT_HISTORY_FACILITY")
    gk = next((k for k in rows[0] if "발전량" in k or k.casefold() == "generation_kwh"), None) if rows else None
    if gk and any(number(r, gk) == 0 for r in rows):
        result.append("ZERO_OR_MISSING_DAYS")
    return result


def _missing_requested_dates(rows, dk, start=None, end=None) -> bool:
    """Whether a closed requested interval has dates absent from the result rows."""
    if not start or not end:
        return False
    try:
        first = date.fromisoformat(str(start))
        last = date.fromisoformat(str(end))
        observed = {date.fromisoformat(str(row.get(dk))) for row in rows if row.get(dk)}
    except (TypeError, ValueError):
        return False
    return any(first + timedelta(days=offset) not in observed for offset in range((last - first).days + 1))


def _generation_caveats(rows, dk, gk, start=None, end=None, **kwargs):
    # Blank values and row-less dates are skipped, never zero: ZERO_OR_MISSING_DAYS per the data dictionary.
    caveats, fac = _caveats(rows, dk, **kwargs), kwargs.get("facilities")
    late = fac and all(str(f).endswith(("06", "07")) for f in fac)  # absent dates precede the data, not gaps
    gaps = _missing_requested_dates(rows, dk, start, end) and not late
    if (gaps or any(number(row, gk) is None for row in rows)) and "ZERO_OR_MISSING_DAYS" not in caveats:
        caveats.append("ZERO_OR_MISSING_DAYS")
    return caveats


def _no_rows(dk, start=None, end=None, empty=None, facilities=None):
    """No rows matched: partial without figures for a closed interval (never a zero), else a refusal."""
    if start and end:  # refused-or-partial for this case is decided in P1-X04
        late = [f for f in facilities or [] if str(f).endswith(("06", "07"))]  # before its data starts
        codes = ["SHORT_HISTORY_FACILITY"] * bool(late) + ["ZERO_OR_MISSING_DAYS"] * (
            len(late) < len(facilities or "-")
        )
        return CalculationResult(empty, [], _evidence("generation", [], dk), codes, "partial")
    return CalculationResult(empty, [], _evidence("generation", [], dk), ["OUT_OF_SCOPE"], "refused")


# Caveats that still describe an answer without figures. Value caveats such as
# UNIT_CORRECTED_2025H1 only apply when a value was used.
_NO_FIGURE_CAVEATS = ("SHORT_HISTORY_FACILITY", "ZERO_OR_MISSING_DAYS")


def _unobserved(rows, dk, fk, gk, start=None, end=None, empty=None, facilities=None):
    """Rows matched but none has an observed generation value: partial, no figures, never a zero."""
    caveats = [
        c
        for c in _generation_caveats(rows, dk, gk, start, end, generation=True, facilities=facilities)
        if c in _NO_FIGURE_CAVEATS
    ]
    return CalculationResult(empty, [], _evidence("generation", rows, dk, fk, gk), caveats, "partial")


def generation_sum(data, start=None, end=None, facilities=None):
    rows, dk, fk = _filtered(data, start, end, facilities)
    if not rows:
        return _no_rows(dk, start, end, facilities=facilities)
    gk, ck, ok = _generation_setup(rows)
    values = [_gen(r, gk, ck, ok) for r in rows]
    observed = [value for value in values if value is not None]
    if not observed:
        return _unobserved(rows, dk, fk, gk, start, end, facilities=facilities)
    total = sum(observed) if observed else None
    figures = [{"metric": "generation_kwh", "value": total}] if total is not None else []
    status = "answered" if observed else "partial"
    return CalculationResult(
        total,
        figures,
        _evidence("generation", rows, dk, fk, gk),
        _generation_caveats(rows, dk, gk, start, end, generation=True, facilities=facilities),
        status,
    )


def daily_generation(data, start=None, end=None, facilities=None):
    rows, dk, fk = _filtered(data, start, end, facilities)
    if not rows:
        return _no_rows(dk, start, end, {}, facilities)
    gk, ck, ok = _generation_setup(rows)
    grouped = defaultdict(float)
    for r in rows:
        value = _gen(r, gk, ck, ok)
        if value is not None:
            grouped[r[dk]] += value
    value = dict(sorted(grouped.items()))
    if not value:
        return _unobserved(rows, dk, fk, gk, start, end, {}, facilities)
    caveats = _generation_caveats(rows, dk, gk, start, end, generation=True, facilities=facilities)
    return CalculationResult(
        value,
        [{"date": d, "value": v} for d, v in value.items()],
        _evidence("generation", rows, dk, fk, gk),
        caveats,
        "answered" if value else "partial",
    )


def daily_generation_average(data, start=None, end=None, facilities=None):
    result = daily_generation(data, start, end, facilities)
    values = list(result.value.values()) if isinstance(result.value, dict) else []
    average = sum(values) / len(values) if values else None
    return CalculationResult(
        average,
        [{"metric": "daily_generation_average", "value": average}],
        result.evidence,
        result.data_caveats,
        "answered" if average is not None else "partial",
    )


def monthly_generation(data, start=None, end=None, facilities=None):
    daily = daily_generation(data, start, end, facilities)
    grouped = defaultdict(float)
    for d, v in daily.value.items() if isinstance(daily.value, dict) else []:
        grouped[d[:7]] += v
    value = dict(sorted(grouped.items()))
    return CalculationResult(
        value, [{"month": m, "value": v} for m, v in value.items()], daily.evidence, daily.data_caveats, daily.status
    )


GENERATION_GROUPINGS = ("month", "week", "day")


def _group_key(day: str, grouping: str) -> str:
    if grouping == "month":
        return day[:7]
    if grouping == "day":
        return day
    if grouping == "week":
        year, week, _ = date.fromisoformat(day).isocalendar()
        return f"{year}-W{week:02d}"
    raise ValueError(f"unsupported generation grouping: {grouping}")


def _group_period(key: str, grouping: str, start=None, end=None) -> tuple[str, str]:
    """Calendar bounds of one group, clipped to the requested closed interval."""
    if grouping == "month":
        first = date.fromisoformat(key + "-01")
        last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    elif grouping == "week":
        year, week = key.split("-W")
        first = date.fromisocalendar(int(year), int(week), 1)
        last = first + timedelta(days=6)
    else:
        first = last = date.fromisoformat(key)
    lo, hi = first.isoformat(), last.isoformat()
    return (max(lo, str(start)) if start else lo), (min(hi, str(end)) if end else hi)


def grouped_generation(data, start=None, end=None, facilities=None, grouping="month", how="sum"):
    """Daily totals (all requested facilities summed per date), grouped by month, ISO week or day.

    how="sum": total per group. how="average": mean of the daily totals over the dates in the group
    that have at least one observed value. Recorded zeros count; absent or fully unobserved dates are
    not filled with zero.
    """
    if how not in ("sum", "average"):
        raise ValueError(f"unsupported aggregation: {how}")
    daily = daily_generation(data, start, end, facilities)
    groups = defaultdict(list)
    for day, total in daily.value.items() if isinstance(daily.value, dict) else []:
        groups[_group_key(day, grouping)].append(total)
    value, figures = {}, []
    for key in sorted(groups):
        totals = groups[key]
        aggregate = sum(totals) if how == "sum" else sum(totals) / len(totals)
        period_start, period_end = _group_period(key, grouping, start, end)
        value[key] = aggregate
        figures.append(
            {
                "group": key,
                "value": aggregate,
                "observed_days": len(totals),
                "period_start": period_start,
                "period_end": period_end,
            }
        )
    return CalculationResult(value, figures, daily.evidence, daily.data_caveats, "answered" if value else daily.status)


def rank_generation_groups(data, start=None, end=None, facilities=None, grouping="month"):
    """Groups ordered by total generation, highest first; ties by group key ascending."""
    grouped = grouped_generation(data, start, end, facilities, grouping, "sum")
    figures = sorted(grouped.figures, key=lambda item: (-item["value"], item["group"]))
    ranked = [dict(item, rank=index) for index, item in enumerate(figures, 1)]
    return CalculationResult(
        [(item["group"], item["value"]) for item in ranked],
        ranked,
        grouped.evidence,
        grouped.data_caveats,
        grouped.status,
    )


def average_utilization(data, start=None, end=None, facilities=None):
    rows, dk, fk = _filtered(data, start, end, facilities)
    if not rows:
        return _no_rows(dk, start, end, facilities=facilities)
    uk = next((k for k in rows[0] if "이용률" in k or k.casefold() == "utilization"), None)
    values = []
    gk = _key(rows, "generation_kwh", "발전량_kWh", "발전량", index=6)
    cap = next((k for k in rows[0] if "용량" in k or "capacity" in k.casefold()), None)
    for r in rows:
        v = number(r, uk) if uk else None
        if v is None and cap and number(r, cap):
            v = (number(r, gk, 0) or 0) / number(r, cap) / 24
        if v is not None:
            values.append(v)
    result = sum(values) / len(values) if values else None
    caveats = _caveats(rows, dk, utilization=True, facilities=facilities)
    if uk and any((number(r, uk) or 0) == 0 for r in rows) and "ZERO_OR_MISSING_DAYS" not in caveats:
        caveats.append("ZERO_OR_MISSING_DAYS")
    return CalculationResult(
        result,
        [{"metric": "utilization", "value": result}],
        _evidence("generation", rows, dk, fk, uk or "utilization"),
        caveats,
        "answered" if result is not None else "partial",
    )


def rank_facilities(data, start=None, end=None, limit=None, facilities=None):
    """Facilities ordered by total generation, highest first; ties by facility ID ascending."""
    rows, dk, fk = _filtered(data, start, end, facilities)
    if not rows:
        return _no_rows(dk, start, end, [], facilities)
    gk, ck, ok = _generation_setup(rows)
    totals = defaultdict(float)
    for r in rows:
        value = _gen(r, gk, ck, ok)
        if value is not None:
            totals[r[fk]] += value
    if not totals:
        return _unobserved(rows, dk, fk, gk, start, end, [])
    ordered = sorted(totals.items(), key=lambda x: (-x[1], x[0]))[:limit]
    return CalculationResult(
        ordered,
        [{"rank": i, "facility_id": f, "value": v} for i, (f, v) in enumerate(ordered, 1)],
        _evidence("generation", rows, dk, fk, gk),
        _caveats(rows, dk, True),
    )


def weather_daily(data, start=None, end=None, facility=None):
    rows = _rows(data)
    dk = _key(rows, "date", "일자", index=1 if "ASOS지점" in rows[0] else 4)
    if facility and any("설비" in k or k.casefold() == "facility_id" for k in rows[0]):
        fk = _key(rows, "facility_id", "설비ID", index=0)
        rows = [r for r in rows if r.get(fk) == facility]
    rows = date_filter(rows, dk, start, end)
    unique = {r[dk]: r for r in rows}
    aliases = {
        "precipitation": ("precipitation", "강수량_mm", "강수량"),
        "sunshine": ("sunshine", "일조합_hr", "일조합"),
        "irradiance": ("irradiance", "일사합_MJm2", "일사합"),
        "temperature": ("temperature", "평균기온_C", "평균기온"),
    }
    found = {}
    for name, candidates in aliases.items():
        try:
            found[name] = _key(list(unique.values()), *candidates)
        except (KeyError, ValueError):
            pass
    values = {}
    figures = []
    for name, key in found.items():
        nums = [number(r, key) for r in unique.values() if number(r, key) is not None]
        values[name] = sum(nums) / len(nums) if nums else None
        figures.append({"metric": name, "value": values[name]})
    caveats = []
    if "irradiance" in found and any(str(d) < "2024-03-07" for d in unique):
        caveats.append("NO_IRRADIANCE_BEFORE_2024_03")
    if any(str(d).startswith("2026") for d in unique) or (start and str(start).startswith("2026")):
        caveats.append("NO_WEATHER_2026")
    return CalculationResult(
        values,
        figures,
        _evidence("weather", rows, dk, *found.values()),
        caveats,
        "answered" if any(v is not None for v in values.values()) else "partial",
    )


def weekly_smp_average(data, start=None, end=None):
    rows = _rows(data)
    dk = _key(rows, "date", "일자", index=0)
    sk = _key(rows, "SMP_weekday_07to18", "SMP_주간평균_07to18", index=2)
    rows = date_filter(rows, dk, start, end)
    weeks = defaultdict(list)
    for r in rows:
        try:
            weeks[date.fromisoformat(r[dk]).isocalendar()[:2]].append(number(r, sk))
        except (ValueError, TypeError):
            pass
    value = {
        w: sum(x for x in vals if x is not None) / len([x for x in vals if x is not None])
        for w, vals in weeks.items()
        if any(x is not None for x in vals)
    }
    return CalculationResult(
        value, [{"week": str(w), "value": v} for w, v in sorted(value.items())], _evidence("smp", rows, dk, sk)
    )


def estimated_settlement(generation_data, smp_data, start=None, end=None, facilities=None):
    gen, dk, fk = _filtered(generation_data, start, end, facilities)
    if not gen:
        return _no_rows(dk, start, end, facilities=facilities)
    gk, ck, ok = _generation_setup(gen)
    smp = _rows(smp_data)
    sd = _key(smp, "date", "일자", index=0)
    sk = _key(smp, "SMP_weekday_07to18", "SMP_주간평균_07to18", index=2)
    by_day = {r[sd]: number(r, sk) for r in date_filter(smp, sd, start, end)}
    # Unobserved generation is skipped, not read as zero, and reported as ZERO_OR_MISSING_DAYS.
    observed = [(r, value) for r in gen if (value := _gen(r, gk, ck, ok)) is not None]
    if not observed:
        return _unobserved(gen, dk, fk, gk, start, end, facilities=facilities)
    total = sum(value * (by_day.get(r[dk]) or 0) for r, value in observed)
    caveats = _generation_caveats(gen, dk, gk, start, end, generation=True, settlement=True, facilities=facilities)
    return CalculationResult(
        total, [{"metric": "estimated_settlement", "value": total}], _evidence("generation", gen, dk, fk, gk), caveats
    )
