"""Match answer figures to expected figures (team internal policy, not an official algorithm).

A candidate pair has the same unit and a value within tolerance.  Its meaning is
then checked on facility and period:

- the figure states them and they agree → confirmed
- the figure states a different facility or period → conflict, never matched
- the figure leaves them empty but the linked evidence filter shows them → confirmed
- nothing confirms them → unknown (matched, but the item needs review)

Pairs are assigned one-to-one over the whole item (maximum weight assignment) so
the result does not depend on figure order.  Required figures outrank recommended
ones, and confirmed meaning outranks unknown meaning.
"""

from __future__ import annotations

import math
import re
from typing import Any

# \b는 한글을 단어 문자로 봐서 "BR-PV03의"·"2025-09-01부터"를 놓친다. 숫자·영문 기준으로 경계를 잡는다
FACILITY = re.compile(r"(?<![A-Za-z0-9])(?:BR|SB)-PV\d{2}(?!\d)")
DATE = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")
CONFIRMED, UNKNOWN, CONFLICT = "confirmed", "unknown", "conflict"
# 필수 > 권장, 확인됨 > 확인 불가 순으로 우선한다(문항당 figure 수가 100개를 넘지 않는다는 전제)
WEIGHTS = {(True, CONFIRMED): 10**6, (True, UNKNOWN): 10**4, (False, CONFIRMED): 10**2, (False, UNKNOWN): 1}


def value_close(expected: float, actual: float, tolerance: float, zero_abs: float) -> bool:
    if expected == 0:
        return abs(actual) <= zero_abs
    return abs(actual - expected) <= tolerance * abs(expected) * (1 + 1e-12)


def answer_figures(answer: Any) -> list[dict[str, Any]]:
    """Usable figures with their original index, in a canonical order (input order does not matter)."""
    figures = answer.get("figures") if isinstance(answer, dict) else None
    usable = []
    for index, figure in enumerate(figures if isinstance(figures, list) else []):
        value = figure.get("value") if isinstance(figure, dict) else None
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            continue
        if isinstance(figure.get("unit"), str):
            usable.append({**figure, "_index": index})

    def order(figure: dict[str, Any]) -> tuple:
        keys = ("unit", "facility_id", "period_start", "period_end", "name")
        return (figure["value"], *(str(figure.get(key) or "") for key in keys), figure["_index"])

    return sorted(usable, key=order)


def _evidence_filter(answer: dict[str, Any], figure: dict[str, Any]) -> str:
    ref, evidence = figure.get("source_ref"), answer.get("evidence")
    if isinstance(ref, bool) or not isinstance(ref, int) or not isinstance(evidence, list):
        return ""
    if 0 <= ref < len(evidence) and isinstance(evidence[ref], dict):
        text = evidence[ref].get("filter")
        return text if isinstance(text, str) else ""
    return ""


def _facility(expected: dict[str, Any], figure: dict[str, Any], filter_text: str) -> tuple[str, str]:
    want = [expected["facility_id"]] if expected.get("facility_id") else expected.get("facilities")
    if not want:
        return CONFIRMED, "설비 해당 없음"
    got = figure.get("facility_id")
    if isinstance(got, str) and got != "ALL":
        return (CONFIRMED, "figure 설비") if [got] == sorted(want) else (CONFLICT, f"figure 설비 {got}")
    if sorted(set(FACILITY.findall(filter_text))) == sorted(want):
        return CONFIRMED, "evidence 설비"
    return UNKNOWN, "설비 확인 불가"


def _period(expected: dict[str, Any], figure: dict[str, Any], filter_text: str) -> tuple[str, str]:
    want = (expected.get("period_start"), expected.get("period_end"))
    if not all(want):
        return CONFIRMED, "기간 해당 없음"
    got = (figure.get("period_start"), figure.get("period_end"))
    for given, wanted in zip(got, want, strict=True):
        if isinstance(given, str) and given != wanted:
            return CONFLICT, f"figure 기간 {got[0]}~{got[1]}"
    if all(isinstance(value, str) for value in got):
        return CONFIRMED, "figure 기간"
    if set(want) <= set(DATE.findall(filter_text)):
        return CONFIRMED, "evidence 기간"
    return UNKNOWN, "기간 확인 불가"


def meaning(expected: dict[str, Any], figure: dict[str, Any], answer: dict[str, Any]) -> tuple[str, list[str]]:
    filter_text = _evidence_filter(answer, figure)
    parts = [_facility(expected, figure, filter_text), _period(expected, figure, filter_text)]
    tiers = {tier for tier, _ in parts}
    tier = CONFLICT if CONFLICT in tiers else UNKNOWN if UNKNOWN in tiers else CONFIRMED
    return tier, [basis for _, basis in parts]


def assign(weights: list[list[int]]) -> list[int | None]:
    """Maximum-weight one-to-one assignment of rows to columns (Hungarian algorithm).

    Weight 0 means no edge; such rows come back as None.
    """
    rows = len(weights)
    if rows == 0:
        return []
    width = max(rows, max(len(row) for row in weights))
    cost = [[-(row[j] if j < len(row) else 0) for j in range(width)] for row in weights]
    inf = float("inf")
    u, v = [0.0] * (rows + 1), [0.0] * (width + 1)
    owner, way = [0] * (width + 1), [0] * (width + 1)
    for i in range(1, rows + 1):
        owner[0], j0 = i, 0
        minv, used = [inf] * (width + 1), [False] * (width + 1)
        while True:
            used[j0], i0, delta, j1 = True, owner[j0], inf, 0
            for j in range(1, width + 1):
                if not used[j]:
                    current = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if current < minv[j]:
                        minv[j], way[j] = current, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(width + 1):
                if used[j]:
                    u[owner[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if owner[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            owner[j0], j0 = owner[j1], j1
    result: list[int | None] = [None] * rows
    for j in range(1, width + 1):
        i = owner[j]
        if i and j - 1 < len(weights[i - 1]) and weights[i - 1][j - 1] > 0:
            result[i - 1] = j - 1
    return result


def _describe(figure: dict[str, Any]) -> dict[str, Any]:
    keys = ("name", "value", "unit", "facility_id", "period_start", "period_end", "source_ref")
    return {"index": figure["_index"], **{key: figure.get(key) for key in keys}}


def match_figures(
    expected: list[dict[str, Any]], answer: dict[str, Any], tolerance: float, zero_abs: float
) -> dict[str, Any]:
    figures = answer_figures(answer)
    weights, notes = [], []
    for want in expected:
        row, row_notes = [], {}
        for column, figure in enumerate(figures):
            weight = 0
            if figure["unit"] == want["unit"] and value_close(want["value"], figure["value"], tolerance, zero_abs):
                tier, basis = meaning(want, figure, answer)
                row_notes[column] = (tier, basis)
                weight = 0 if tier == CONFLICT else WEIGHTS[(bool(want["required"]), tier)]
            row.append(weight)
        weights.append(row)
        notes.append(row_notes)
    chosen = assign(weights)
    results = []
    for want, column, row_notes in zip(expected, chosen, notes, strict=True):
        same_unit = [f for f in figures if f["unit"] == want["unit"]]
        result: dict[str, Any] = {
            **{key: want.get(key) for key in ("key", "name", "unit", "required", "value", "facility_id")},
            **{key: want.get(key) for key in ("facilities", "period_start", "period_end")},
            "matched": None,
            "conflicts": [{**_describe(figures[c]), "basis": b} for c, (t, b) in row_notes.items() if t == CONFLICT],
            "nearest": None,
        }
        if column is not None:
            tier, basis = row_notes[column]
            result["matched"] = {**_describe(figures[column]), "meaning": tier, "basis": basis}
        elif same_unit and want["value"] != 0:
            near = min(same_unit, key=lambda f: abs(f["value"] - want["value"]))
            result["nearest"] = {**_describe(near), "rel_error": (near["value"] - want["value"]) / abs(want["value"])}
        results.append(result)
    used = {figures[c]["_index"] for c in chosen if c is not None}
    return {"figures": results, "unmatched_answer_figures": sorted({f["_index"] for f in figures} - used)}
