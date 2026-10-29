"""Review aid for the evidence metric: can each number in ``answer_summary`` be traced?

Numbers are traced by meaning, not by appearing somewhere in the answer:
calculated values → a figure value (display rounding allowed), dates → figure
periods or evidence filter dates, facility ids → figure or filter facilities,
numbers the question itself contains → the request, remaining numbers in a filter
condition → the condition.  ``row_count`` is never a trace target.  The evaluator
scores evidence by hand, so this result only lists what a person should check.
"""

from __future__ import annotations

import re
from typing import Any

from .score_match import FACILITY

ISO_DAY = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
ISO_MONTH = re.compile(r"(?<![\d-])(\d{4})-(\d{2})(?![\d-])")
NUMBER = re.compile(r"(?<![\d.])(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)\s*(만|억)?\s*([년월일위])?")
SCALE = {"만": 10**4, "억": 10**8}


def _number(text: str) -> tuple[float, int]:
    plain = text.replace(",", "")
    return float(plain), len(plain.split(".")[1]) if "." in plain else 0


def _dates(answer: dict[str, Any]) -> set[str]:
    dates = set()
    for figure in answer.get("figures") or []:
        if isinstance(figure, dict):
            dates.update(v for v in (figure.get("period_start"), figure.get("period_end")) if isinstance(v, str))
    for evidence in answer.get("evidence") or []:
        if isinstance(evidence, dict) and isinstance(evidence.get("filter"), str):
            dates.update("-".join(m) for m in ISO_DAY.findall(evidence["filter"]))
    return dates


def _filters(answer: dict[str, Any]) -> str:
    texts = [e.get("filter") for e in answer.get("evidence") or [] if isinstance(e, dict)]
    return " ".join(text for text in texts if isinstance(text, str))


def _figure_values(answer: dict[str, Any]) -> list[float]:
    values = []
    for figure in answer.get("figures") or []:
        value = figure.get("value") if isinstance(figure, dict) else None
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            values.append(float(value))
    return values


def _plain_numbers(text: str) -> set[float]:
    text = FACILITY.sub(" ", ISO_DAY.sub(" ", text))
    return {_number(match.group(1))[0] for match in NUMBER.finditer(text)}


def trace_summary(answer: dict[str, Any], question: str) -> dict[str, Any]:
    summary = answer.get("answer_summary") if isinstance(answer.get("answer_summary"), str) else ""
    dates, filters, values = _dates(answer), _filters(answer), _figure_values(answer)
    facilities = set(FACILITY.findall(filters)) | {
        f.get("facility_id") for f in answer.get("figures") or [] if isinstance(f, dict)
    }
    asked, conditions = _plain_numbers(question), _plain_numbers(filters)
    years = {d[:4] for d in dates}
    months = {d[:7] for d in dates}
    traced: list[dict[str, str]] = []
    untraced: list[str] = []

    def mark(text: str, category: str | None) -> None:
        (traced.append({"text": text, "category": category}) if category else untraced.append(text))

    rest = summary
    for match in ISO_DAY.finditer(summary):
        mark(match.group(0), "기간" if match.group(0) in dates else None)
    rest = ISO_DAY.sub(" ", rest)
    for match in ISO_MONTH.finditer(rest):
        mark(match.group(0), "기간" if match.group(0) in months else None)
    rest = ISO_MONTH.sub(" ", rest)
    for facility in FACILITY.findall(rest):
        mark(facility, "설비" if facility in facilities else None)
    rest = FACILITY.sub(" ", rest)
    for match in NUMBER.finditer(rest):
        text, scale, suffix = match.group(1), match.group(2), match.group(3)
        value, decimals = _number(text)
        factor = SCALE.get(scale or "", 1)
        half = 0.5 * 10**-decimals * factor + 1e-9
        if suffix == "년" and text in years:
            category: str | None = "기간"
        elif suffix == "월" and any(m.endswith(f"-{int(value):02d}") for m in months):
            category = "기간"
        elif suffix == "일" and any(d.endswith(f"-{int(value):02d}") for d in dates):
            category = "기간"
        elif any(abs(v - value * factor) <= half for v in values):
            category = "figure"
        elif value in asked:
            category = "질문"
        elif value in conditions:
            category = "조건"
        else:
            category = None
        mark(match.group(0).strip(), category)
    evidence = answer.get("evidence") if isinstance(answer.get("evidence"), list) else []
    bad_refs = [
        index
        for index, figure in enumerate(answer.get("figures") or [])
        if not isinstance(figure, dict)
        or isinstance(figure.get("source_ref"), bool)
        or not isinstance(figure.get("source_ref"), int)
        or not 0 <= figure["source_ref"] < len(evidence)
    ]
    return {
        "traced": traced,
        "untraced": untraced,
        "bad_source_refs": bad_refs,
        "auto_ok": not untraced and not bad_refs,
    }
