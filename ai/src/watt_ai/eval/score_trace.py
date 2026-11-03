"""Review aid for the evidence metric: can each number in ``answer_summary`` be traced?

Spec 07 §6 (and DEC-20261028-04 §4) asks that every number in the summary be
traceable to figures or evidence, so numbers are traced by meaning, never by
appearing somewhere in the answer or the question:
calculated values → a figure value (display rounding allowed), dates → figure
periods or evidence filter dates, or a data-period boundary the answer's own
evidence allows (``score_spans``, DEC-20261028-04 보완 7), facility ids and display numbers ("#3") → a
facility in the figures or filters, filter numbers → the condition, only when
used in a comparison ("20mm 이상").  A number that appears only in the question
is not traced.  ``row_count`` is never a trace target.

Each figure's own facility and period are also checked against the evidence its
``source_ref`` points to, using only the simple conditions the matcher reads: a
figure outside that range is a mismatch, a figure inside a wider range is fine
(a ranked day inside the yearly candidate range), and an unreadable filter
leaves the figure unverified.  The evaluator scores evidence by hand, so this
result only lists what a person should check.
"""

from __future__ import annotations

import re
from typing import Any

from watt_contracts import UNITS

from .score_match import FACILITY, explicit_facilities, explicit_range
from .score_spans import DataSpans, boundary_dates

ISO_DAY = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
ISO_MONTH = re.compile(r"(?<![\d-])(\d{4})-(\d{2})(?![\d-])")
NUMBER = re.compile(r"(?<![\d.])(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)\s*(만|억)?\s*([년월일위])?")
SCALE = {"만": 10**4, "억": 10**8}
# 비교 조건을 다시 말하는 숫자: "20mm 이상"·"20 kWh보다"·">= 20"
COMPARED_AFTER = re.compile(r"\s*\S*?\s*(?:이상|이하|초과|미만|넘|보다)")
COMPARED_BEFORE = re.compile(r"(?:>=|<=|>|<|≥|≤)\s*$")
# 설비 표시 번호("보령 #3태양광"의 3)
DISPLAY_NUMBER = re.compile(r"#\s*$")


# 숫자가 든 단위(`MJ/m2`)의 숫자는 수치가 아니다. 값 뒤에 붙은 단위만 지운다
DIGIT_UNITS = re.compile(
    r"(?<=[\d\s])(?:" + "|".join(re.escape(u) for u in UNITS if any(c.isdigit() for c in u)) + r")(?![A-Za-z0-9])"
)


def _number(text: str) -> tuple[float, int]:
    plain = text.replace(",", "")
    return float(plain), len(plain.split(".")[1]) if "." in plain else 0


def _plain_numbers(text: str) -> set[float]:
    """날짜와 설비 ID 속 숫자를 뺀 숫자들."""
    text = FACILITY.sub(" ", ISO_DAY.sub(" ", text))
    return {_number(match.group(1))[0] for match in NUMBER.finditer(text)}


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


def _ref_scope(figure: dict[str, Any], filter_text: str) -> tuple[list[str], list[str]]:
    """figure의 설비·기간이 참조한 evidence의 단순 조건 안에 있는지. (범위 충돌, 해석 불가)."""
    conflicts, unreadable = [], []
    facility = figure.get("facility_id")
    if isinstance(facility, str) and facility != "ALL":
        allowed = explicit_facilities(filter_text)
        if allowed is None:
            unreadable.append("설비")
        elif facility not in allowed:
            conflicts.append(f"설비 {facility} ∉ {sorted(allowed)}")
    start, end = (v if isinstance(v, str) else None for v in (figure.get("period_start"), figure.get("period_end")))
    if start or end:
        span = explicit_range(filter_text)
        if span is None:
            unreadable.append("기간")
        elif not (span[0] <= (start or end or "") and (end or start or "") <= span[1]):
            conflicts.append(f"기간 {start}~{end} ⊄ {span[0]}~{span[1]}")
    return conflicts, unreadable


def _ref_checks(answer: dict[str, Any]) -> tuple[list[int], list[dict[str, Any]], list[dict[str, Any]]]:
    """source_ref 검사: 인덱스 범위 밖, 참조 범위와 충돌, 참조 조건 해석 불가."""
    evidence = answer.get("evidence") if isinstance(answer.get("evidence"), list) else []
    figures = answer.get("figures") if isinstance(answer.get("figures"), list) else []
    bad, mismatch, unverified = [], [], []
    for index, figure in enumerate(figures):
        ref = figure.get("source_ref") if isinstance(figure, dict) else None
        if isinstance(ref, bool) or not isinstance(ref, int) or not 0 <= ref < len(evidence):
            bad.append(index)
            continue
        target = evidence[ref] if isinstance(evidence[ref], dict) else {}
        text = target.get("filter") if isinstance(target.get("filter"), str) else ""
        conflicts, unreadable = _ref_scope(figure, text)
        if conflicts:
            mismatch.append({"figure": index, "source_ref": ref, "reasons": conflicts})
        elif unreadable:
            unverified.append({"figure": index, "source_ref": ref, "unreadable": unreadable})
    return bad, mismatch, unverified


def _suffix_period(text: str, value: float, suffix: str, own: set[str], boundary: set[str]) -> str | None:
    """ "2024년"·"3월"·"7일": 연도는 그대로, 월·일은 끝자리가 같은 달·날짜가 있는지로 본다(기존 규칙과 같다)."""
    if suffix == "년":
        return _period(text, own, boundary)
    tail = f"-{int(value):02d}"
    hits = {key for key, values in (("기간", own), ("데이터 기간", boundary)) if any(v.endswith(tail) for v in values)}
    return "기간" if "기간" in hits else "데이터 기간" if hits else None


def _period(text: str, own: set[str], boundary: set[str]) -> str | None:
    """답의 기간(figure·evidence)이면 "기간", 이 답이 인용해도 되는 데이터 기간 경계면 "데이터 기간"."""
    return "기간" if text in own else "데이터 기간" if text in boundary else None


def trace_summary(answer: dict[str, Any], spans: DataSpans | None = None) -> dict[str, Any]:
    """`spans`가 없으면(제공 파일을 못 읽음) 데이터 기간 경계 날짜는 추적하지 않는다."""
    summary = answer.get("answer_summary") if isinstance(answer.get("answer_summary"), str) else ""
    dates, filters, values = _dates(answer), _filters(answer), _figure_values(answer)
    bounds = boundary_dates(answer, spans) if spans else set()
    facilities = set(FACILITY.findall(filters)) | {
        f["facility_id"] for f in _dicts(answer, "figures") if isinstance(f.get("facility_id"), str)
    }
    display_numbers = {int(f[-2:]) for f in facilities if FACILITY.fullmatch(f)}
    conditions = _plain_numbers(filters)
    years, bound_years = {d[:4] for d in dates}, {d[:4] for d in bounds}
    months, bound_months = {d[:7] for d in dates}, {d[:7] for d in bounds}
    traced: list[dict[str, str]] = []
    untraced: list[str] = []

    def mark(text: str, category: str | None) -> None:
        (traced.append({"text": text, "category": category}) if category else untraced.append(text))

    rest = summary
    for match in ISO_DAY.finditer(summary):
        mark(match.group(0), _period(match.group(0), dates, bounds))
    rest = ISO_DAY.sub(" ", rest)
    for match in ISO_MONTH.finditer(rest):
        mark(match.group(0), _period(match.group(0), months, bound_months))
    rest = ISO_MONTH.sub(" ", rest)
    for facility in FACILITY.findall(rest):
        mark(facility, "설비" if facility in facilities else None)
    rest = DIGIT_UNITS.sub(" ", FACILITY.sub(" ", rest))
    for match in NUMBER.finditer(rest):
        text, scale, suffix = match.group(1), match.group(2), match.group(3)
        value, decimals = _number(text)
        factor = SCALE.get(scale or "", 1)
        half = 0.5 * 10**-decimals * factor + 1e-9
        compared = COMPARED_AFTER.match(rest, match.end(1)) or COMPARED_BEFORE.search(rest, 0, match.start(1))
        period = {"년": (years, bound_years), "월": (months, bound_months), "일": (dates, bounds)}.get(suffix or "")
        if period and (hit := _suffix_period(text, value, suffix or "", *period)):
            category: str | None = hit
        elif DISPLAY_NUMBER.search(rest, 0, match.start(1)) and value.is_integer() and int(value) in display_numbers:
            category = "설비"
        elif any(abs(v - value * factor) <= half for v in values):
            category = "figure"
        elif compared and value in conditions:
            category = "조건"
        else:
            category = None
        mark(match.group(0).strip(), category)
    bad_refs, mismatch, unverified = _ref_checks(answer)
    return {
        "traced": traced,
        "untraced": untraced,
        "bad_source_refs": bad_refs,
        "ref_mismatch": mismatch,
        "ref_unverified": unverified,
        "auto_ok": not untraced and not bad_refs and not mismatch and not unverified,
    }
