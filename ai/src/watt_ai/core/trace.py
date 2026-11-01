"""요약 숫자 추적(DEC-20261028-04 4절·보완 7): `answer_summary`의 숫자가 어디서 왔는지 뜻으로 확인한다.

| 숫자 | 추적 대상 |
|---|---|
| 계산 수치 | figures 값과 표시 자릿수 기준 반올림 일치(±1%는 쓰지 않는다) |
| 날짜·월·연도 | figure 기간, evidence filter(0행 근거 포함), 요청 인자, 데이터 기간 경계(`TraceContext.boundary_dates`) |
| 설비 번호(`BR-PV03`, `#3`) | figures·evidence filter·요청 인자의 설비 |
| 조건 임계값 | evidence filter 숫자, 비교 표현("20mm 이상")일 때만 |

질문에만 나오는 숫자는 추적하지 않는다. 날짜·설비 번호를 정규식으로 일괄 무시하지 않는다.
`row_count`는 추적 대상이 아니다. 데이터 기간 경계는 호출자가 `Frames`에서 구해 넘긴다(여기서 파일을 읽지 않는다).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

FACILITY = re.compile(r"(?<![A-Za-z0-9])(?:BR|SB)-PV\d{2}(?!\d)")
ISO_DAY = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
ISO_MONTH = re.compile(r"(?<![\d-])(\d{4})-(\d{2})(?![\d-])")
NUMBER = re.compile(r"(?<![\d.])(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)\s*(만|억)?\s*([년월일위])?")
SCALE = {"만": 10**4, "억": 10**8}
COMPARED_AFTER = re.compile(r"\s*\S*?\s*(?:이상|이하|초과|미만|넘|보다)")
COMPARED_BEFORE = re.compile(r"(?:>=|<=|>|<|≥|≤)\s*$")
DISPLAY_NUMBER = re.compile(r"#\s*$")


@dataclass(frozen=True)
class TraceContext:
    """답 밖에서 오는 추적 재료. 모두 코드가 구한 값이다(LLM 출력 아님)."""

    request_dates: frozenset[str] = frozenset()  # 요청 인자의 시작·종료일(일·월 표기 모두)
    request_facilities: frozenset[str] = frozenset()  # 요청 인자에 나온 설비 ID
    boundary_dates: frozenset[str] = frozenset()  # 이 답이 인용해도 되는 데이터 기간 경계(바깥 이웃 포함)


def _dicts(answer: Mapping[str, Any], key: str) -> list[Mapping[str, Any]]:
    value = answer.get(key)
    return [x for x in value if isinstance(x, Mapping)] if isinstance(value, list) else []


def _number(text: str) -> tuple[float, int]:
    plain = text.replace(",", "")
    return float(plain), len(plain.split(".")[1]) if "." in plain else 0


def figure_values(answer: Mapping[str, Any]) -> list[float]:
    values = []
    for figure in _dicts(answer, "figures"):
        value = figure.get("value")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            try:
                values.append(float(value))
            except OverflowError:
                continue
    return values


def _filters(answer: Mapping[str, Any]) -> str:
    return " ".join(e["filter"] for e in _dicts(answer, "evidence") if isinstance(e.get("filter"), str))


def _own_dates(answer: Mapping[str, Any], context: TraceContext) -> set[str]:
    dates = set(context.request_dates)
    for figure in _dicts(answer, "figures"):
        dates.update(v for v in (figure.get("period_start"), figure.get("period_end")) if isinstance(v, str))
    dates.update("-".join(m) for m in ISO_DAY.findall(_filters(answer)))
    return dates


def _plain_numbers(text: str) -> set[float]:
    text = FACILITY.sub(" ", ISO_DAY.sub(" ", text))
    return {_number(m.group(1))[0] for m in NUMBER.finditer(text)}


def _period_hit(text: str, own: set[str], boundary: set[str]) -> bool:
    return text in own or text in boundary


def _suffix_hit(value: float, suffix: str, own: set[str], boundary: set[str]) -> bool:
    """ "2024년"은 연도 그대로, "3월"·"7일"은 끝자리가 같은 월·날짜가 있는지로 본다."""
    if suffix == "년":
        return f"{int(value):04d}" in own | boundary
    tail = f"-{int(value):02d}"
    return any(v.endswith(tail) for v in own | boundary)


def untraced_numbers(answer: Mapping[str, Any], context: TraceContext | None = None) -> list[str]:
    """추적되지 않는 요약 숫자(원문 조각) 목록. 비어 있어야 통과."""
    context = context or TraceContext()
    summary = answer.get("answer_summary") if isinstance(answer.get("answer_summary"), str) else ""
    own, bounds = _own_dates(answer, context), set(context.boundary_dates)
    filters, values = _filters(answer), figure_values(answer)
    facilities = (
        set(FACILITY.findall(filters))
        | set(context.request_facilities)
        | {f["facility_id"] for f in _dicts(answer, "figures") if isinstance(f.get("facility_id"), str)}
    )
    display = {int(f[-2:]) for f in facilities if FACILITY.fullmatch(f)}
    conditions = _plain_numbers(filters)
    by_year = ({d[:4] for d in own}, {d[:4] for d in bounds})
    by_month = ({d[:7] for d in own}, {d[:7] for d in bounds})
    periods = {"년": by_year, "월": by_month, "일": (own, bounds)}
    untraced: list[str] = []

    rest = summary
    for m in ISO_DAY.finditer(summary):
        if not _period_hit(m.group(0), own, bounds):
            untraced.append(m.group(0))
    rest = ISO_DAY.sub(" ", rest)
    for m in ISO_MONTH.finditer(rest):
        if not _period_hit(m.group(0), *by_month):
            untraced.append(m.group(0))
    rest = ISO_MONTH.sub(" ", rest)
    untraced += [f for f in FACILITY.findall(rest) if f not in facilities]
    rest = FACILITY.sub(" ", rest)
    for m in NUMBER.finditer(rest):
        text, scale, suffix = m.group(1), m.group(2), m.group(3) or ""
        value, decimals = _number(text)
        factor = SCALE.get(scale or "", 1)
        half = 0.5 * 10**-decimals * factor + 1e-9
        compared = COMPARED_AFTER.match(rest, m.end(1)) or COMPARED_BEFORE.search(rest, 0, m.start(1))
        scope = periods.get(suffix)
        if scope and _suffix_hit(value, suffix, *scope):
            continue
        if DISPLAY_NUMBER.search(rest, 0, m.start(1)) and value.is_integer() and int(value) in display:
            continue
        if any(abs(v - value * factor) <= half for v in values) or (compared and value in conditions):
            continue
        untraced.append(m.group(0).strip())
    return untraced


def source_refs_valid(answer: Mapping[str, Any]) -> bool:
    """모든 figure가 숫자 값과 evidence 범위 안의 정수 `source_ref`를 가진다."""
    figures, evidence = answer.get("figures"), answer.get("evidence")
    if not isinstance(figures, list) or not isinstance(evidence, list):
        return False
    for figure in figures:
        if not isinstance(figure, Mapping):
            return False
        value, ref = figure.get("value"), figure.get("source_ref")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        if isinstance(ref, bool) or not isinstance(ref, int) or not 0 <= ref < len(evidence):
            return False
    return True
