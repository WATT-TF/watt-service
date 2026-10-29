"""Review aid for the evidence metric: can each number in ``answer_summary`` be traced?

Numbers are traced by meaning, not by appearing somewhere in the answer:
calculated values → a figure value (display rounding allowed), dates → figure
periods or evidence filter dates, facility ids → figure or filter facilities.
A number equal to one in the question or a filter counts only as a restatement:
the question's number with the same word or unit right after it ("#3태양광",
"2024년"), or a filter number (or that question number) used in a comparison
("20mm 이상").  A number
carrying a figure unit could be a calculated value, so a bare value match never
traces it.  ``row_count`` is never a trace target.  The evaluator scores evidence
by hand, so this result only lists what a person should check.
"""

from __future__ import annotations

import re
from typing import Any

from .score_match import FACILITY

ISO_DAY = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
ISO_MONTH = re.compile(r"(?<![\d-])(\d{4})-(\d{2})(?![\d-])")
NUMBER = re.compile(r"(?<![\d.])(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)\s*(만|억)?\s*([년월일위])?")
SCALE = {"만": 10**4, "억": 10**8}
# 숫자 바로 뒤 단위(영문·기호 묶음) 또는 첫 한글 글자
TAIL = re.compile(r"\s*([A-Za-z%°℃²/]+|[가-힣])")
# 비교 조건을 다시 말하는 숫자: "20mm 이상"·"20 kWh보다"·">= 20"
COMPARED_AFTER = re.compile(r"\s*\S*?\s*(?:이상|이하|초과|미만|넘|보다)")
COMPARED_BEFORE = re.compile(r"(?:>=|<=|>|<|≥|≤)\s*$")


def _number(text: str) -> tuple[float, int]:
    plain = text.replace(",", "")
    return float(plain), len(plain.split(".")[1]) if "." in plain else 0


def _tail(text: str) -> str:
    match = TAIL.match(text)
    return match.group(1) if match else ""


def _mentions(text: str) -> set[tuple[float, str]]:
    """숫자와 바로 뒤 단위·글자. 날짜와 설비 ID 속 숫자는 뺀다."""
    text = FACILITY.sub(" ", ISO_DAY.sub(" ", text))
    return {(_number(match.group(1))[0], _tail(text[match.end(1) :])) for match in NUMBER.finditer(text)}


def _dicts(answer: dict[str, Any], key: str) -> list[dict[str, Any]]:
    """스키마가 틀린 답도 채점을 멈추지 않도록, 목록이 아니거나 객체가 아닌 항목은 건너뛴다."""
    value = answer.get(key)
    return [entry for entry in value if isinstance(entry, dict)] if isinstance(value, list) else []


def _dates(answer: dict[str, Any]) -> set[str]:
    dates = set()
    for figure in _dicts(answer, "figures"):
        dates.update(v for v in (figure.get("period_start"), figure.get("period_end")) if isinstance(v, str))
    dates.update("-".join(m) for m in ISO_DAY.findall(_filters(answer)))
    return dates


def _filters(answer: dict[str, Any]) -> str:
    return " ".join(e["filter"] for e in _dicts(answer, "evidence") if isinstance(e.get("filter"), str))


def _figure_values(answer: dict[str, Any]) -> list[float]:
    values = []
    for figure in _dicts(answer, "figures"):
        value = figure.get("value")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            try:
                values.append(float(value))
            except OverflowError:  # float로 바꿀 수 없는 큰 정수
                continue
    return values


def trace_summary(answer: dict[str, Any], question: Any) -> dict[str, Any]:
    summary = answer.get("answer_summary") if isinstance(answer.get("answer_summary"), str) else ""
    dates, filters, values = _dates(answer), _filters(answer), _figure_values(answer)
    facilities = set(FACILITY.findall(filters)) | {
        f["facility_id"] for f in _dicts(answer, "figures") if isinstance(f.get("facility_id"), str)
    }
    asked = _mentions(question if isinstance(question, str) else "")
    conditions = {value for value, _ in _mentions(filters)}
    units = {_tail(f["unit"]) for f in _dicts(answer, "figures") if isinstance(f.get("unit"), str)}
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
        tail = _tail(rest[match.end(1) :])
        compared = COMPARED_AFTER.match(rest, match.end(1)) or COMPARED_BEFORE.search(rest, 0, match.start(1))
        if suffix == "년" and text in years:
            category: str | None = "기간"
        elif suffix == "월" and any(m.endswith(f"-{int(value):02d}") for m in months):
            category = "기간"
        elif suffix == "일" and any(d.endswith(f"-{int(value):02d}") for d in dates):
            category = "기간"
        elif any(abs(v - value * factor) <= half for v in values):
            category = "figure"
        elif (value, tail) in asked and tail not in units:
            category = "질문"  # 질문의 숫자를 같은 말로 다시 씀(figure 단위가 붙으면 계산값과 구분할 수 없음)
        elif compared and (value in conditions or (value, tail) in asked):
            category = "조건"
        else:
            category = None
        mark(match.group(0).strip(), category)
    evidence = answer.get("evidence") if isinstance(answer.get("evidence"), list) else []
    figures = answer.get("figures") if isinstance(answer.get("figures"), list) else []
    bad_refs = [
        index
        for index, figure in enumerate(figures)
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
