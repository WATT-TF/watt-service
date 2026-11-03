"""요약 숫자 추적(DEC-20261028-04 4절·보완 7): `answer_summary`의 숫자가 어디서 왔는지 뜻으로 확인한다.

| 숫자 | 추적 대상 |
|---|---|
| 계산 수치 | figures 값과 표시 자릿수 기준 반올림 일치(±1%는 쓰지 않는다) |
| 날짜·월·연도 | figure 기간, evidence filter(0행 근거 포함), 요청 인자, 데이터 기간 경계(`TraceContext.boundary_dates`). 연·월·일을 이어 쓰면 전체를 한 날짜로 비교한다 |
| 연도 없는 "N월" | 이 답의 기간(figure·evidence·요청)만. 항상 인정되는 데이터 기간 경계로는 통과하지 않는다 |
| 연도 없는 "M월 D일" | 이 답의 기간에 있는 날짜만 |
| 단독 "N일" | 일수로 본다: 단위가 `일`인 figure 값 또는 figure 기간의 일수. 날짜 끝자리나 다른 단위 값으로 통과하지 않는다 |
| 설비 번호(`BR-PV03`, `#3`) | figures·evidence filter·요청 인자의 설비 |
| 조건 임계값 | evidence filter 숫자, 비교 표현("20mm 이상")일 때만 |

질문에만 나오는 숫자는 추적하지 않는다. 날짜·설비 번호를 정규식으로 일괄 무시하지 않는다.
`row_count`는 추적 대상이 아니다. 데이터 기간 경계는 호출자가 `Frames`에서 구해 넘긴다(여기서 파일을 읽지 않는다).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from watt_contracts import UNITS

# 설비 ID 모양. 마스터에 없는 ID도 한 덩어리로 잡아 "없는 설비"로 보고한다(ID 속 숫자를 계산 수치로 오인하지 않게)
FACILITY_SHAPE = r"[A-Z]{2,}-[A-Z]+\d+"
TRAILING_DIGITS = re.compile(r"(\d+)$")
ISO_DAY = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
ISO_MONTH = re.compile(r"(?<![\d-])(\d{4})-(\d{2})(?![\d-])")
KO_YMD = re.compile(r"(?<![\d.,])(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일")
KO_YM = re.compile(r"(?<![\d.,])(\d{4})\s*년\s*(\d{1,2})\s*월")
KO_MD = re.compile(r"(?<![\d.,])(\d{1,2})\s*월\s*(\d{1,2})\s*일")
NUMBER = re.compile(r"(?<![\d.])(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)\s*(만|억)?\s*([년월일위])?")
SCALE = {"만": 10**4, "억": 10**8}
COMPARED_AFTER = re.compile(r"\s*\S*?\s*(?:이상|이하|초과|미만|넘|보다)")
COMPARED_BEFORE = re.compile(r"(?:>=|<=|>|<|≥|≤)\s*$")
DISPLAY_NUMBER = re.compile(r"#\s*$")
DAY_UNIT = "일"
# 숫자가 든 단위(`MJ/m2`)의 숫자는 수치가 아니다. 값 뒤에 붙은 단위만 지운다
DIGIT_UNITS = re.compile(
    r"(?<=[\d\s])(?:" + "|".join(re.escape(u) for u in UNITS if any(c.isdigit() for c in u)) + r")(?![A-Za-z0-9])"
)


@dataclass(frozen=True)
class TraceContext:
    """답 밖에서 오는 추적 재료. 요청 인자는 도구 검증을 통과한 계획 인자이고, 나머지는 코드가 데이터에서 구한다."""

    request_dates: frozenset[str] = frozenset()  # 요청 인자의 시작·종료일(일·월 표기 모두)
    request_facilities: frozenset[str] = frozenset()  # 요청 인자에 나온 설비 ID
    boundary_dates: frozenset[str] = frozenset()  # 이 답이 인용해도 되는 데이터 기간 경계(바깥 이웃 포함)
    known_facilities: frozenset[str] = frozenset()  # 00 마스터의 설비 ID(모양이 달라도 설비 ID로 읽는다)


def facility_pattern(known: Iterable[str] = ()) -> re.Pattern[str]:
    """마스터 ID(긴 것 먼저)와 일반 ID 모양을 한 덩어리로 찾는 패턴."""
    names = [re.escape(x) for x in sorted(known, key=len, reverse=True)]
    return re.compile(rf"(?<![A-Za-z0-9])(?:{'|'.join([*names, FACILITY_SHAPE])})(?![A-Za-z0-9])")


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


def _plain_numbers(text: str, facility: re.Pattern[str]) -> set[float]:
    text = facility.sub(" ", ISO_DAY.sub(" ", text))
    return {_number(m.group(1))[0] for m in NUMBER.finditer(text)}


def _period_days(answer: Mapping[str, Any]) -> set[float]:
    """figure 기간의 일수("30일 합계")."""
    days = set()
    for figure in _dicts(answer, "figures"):
        try:
            days.add(
                float((date.fromisoformat(figure["period_end"]) - date.fromisoformat(figure["period_start"])).days + 1)
            )
        except (KeyError, TypeError, ValueError):
            continue
    return days


def _take_dates(text: str, own: set[str], bounds: set[str]) -> tuple[str, list[str]]:
    """전체 날짜 표기를 비교하고 지운다(ISO → 한글 연월일 → 한글 연월 → 한글 월일 순)."""
    months = ({d[:7] for d in own}, {d[:7] for d in bounds})
    allowed = own | bounds
    tails = {d[5:] for d in own if len(d) == 10}  # 연도가 없으면 항상 인정되는 경계로 통과시키지 않는다
    untraced: list[str] = []

    def sweep(pattern: re.Pattern[str], key: Callable[[re.Match[str]], str], pool: set[str]) -> None:
        nonlocal text
        untraced.extend(m.group(0) for m in pattern.finditer(text) if key(m) not in pool)
        text = pattern.sub(" ", text)

    sweep(ISO_DAY, lambda m: m.group(0), allowed)
    sweep(ISO_MONTH, lambda m: m.group(0), months[0] | months[1])
    sweep(KO_YMD, lambda m: f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}", allowed)
    sweep(KO_YM, lambda m: f"{m[1]}-{int(m[2]):02d}", months[0] | months[1])
    sweep(KO_MD, lambda m: f"{int(m[1]):02d}-{int(m[2]):02d}", tails)
    return text, untraced


def untraced_numbers(answer: Mapping[str, Any], context: TraceContext | None = None) -> list[str]:
    """추적되지 않는 요약 숫자(원문 조각) 목록. 비어 있어야 통과."""
    context = context or TraceContext()
    summary = answer.get("answer_summary") if isinstance(answer.get("answer_summary"), str) else ""
    own, bounds = _own_dates(answer, context), set(context.boundary_dates)
    filters, values = _filters(answer), figure_values(answer)
    pattern = facility_pattern(context.known_facilities)
    facilities = (
        set(pattern.findall(filters))
        | set(context.request_facilities)
        | {f["facility_id"] for f in _dicts(answer, "figures") if isinstance(f.get("facility_id"), str)}
    )
    display = {int(m[1]) for m in map(TRAILING_DIGITS.search, facilities) if m}
    conditions = _plain_numbers(filters, pattern)
    years = {d[:4] for d in own | bounds}
    own_months = {d[5:7] for d in own if len(d) >= 7}
    day_counts = _period_days(answer) | {
        float(f["value"]) for f in _dicts(answer, "figures") if f.get("unit") == DAY_UNIT and f.get("value") is not None
    }

    rest, untraced = _take_dates(summary, own, bounds)
    untraced += [f for f in pattern.findall(rest) if f not in facilities]
    rest = DIGIT_UNITS.sub(" ", pattern.sub(" ", rest))
    for m in NUMBER.finditer(rest):
        text, scale, suffix = m.group(1), m.group(2), m.group(3) or ""
        value, decimals = _number(text)
        factor = SCALE.get(scale or "", 1)
        half = 0.5 * 10**-decimals * factor + 1e-9
        compared = COMPARED_AFTER.match(rest, m.end(1)) or COMPARED_BEFORE.search(rest, 0, m.start(1))
        if suffix in ("년", "월", "일"):  # 날짜 단위 숫자는 계산 수치나 조건 숫자로 통과하지 않는다
            pool = {"년": years, "월": own_months}.get(suffix)
            hit = value in day_counts if pool is None else f"{int(value):0{4 if suffix == '년' else 2}d}" in pool
            if not hit:
                untraced.append(m.group(0).strip())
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
