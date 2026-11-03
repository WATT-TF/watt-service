"""템플릿 요약(DEC-20261027-03 "템플릿 요약 문구 형식"): 조립한 답 → 최대 3문장 `answer_summary`.

| status | 1문장 | 2문장 | 3문장 |
|---|---|---|---|
| answered | 요청 결과 | 계산 기준(`summary_basis`) | 데이터 한계 |
| partial | 제공한 결과 | 제공하지 못한 부분과 사유 | 제공한 값의 데이터 한계·계산 기준 |
| refused | 답할 수 없는 사유 | 거부 대안(`refusal_text`) | 데이터 한계 |

숫자를 계산하지 않는다. 값은 figures를 표시 자릿수로 옮기고 날짜·설비는 figure 기간·설비만 쓴다.
1문장(요청 결과)은 `SummaryParts.head`, 나머지는 `tail`이다. 서술기(`composer`)는 `head`만 다시 쓴다.
2·3문장을 먼저 만들고 스키마 600자에서 남은 길이를 1문장에 준다. 수치를 다 못 쓰면 앞쪽(주 결과)과 뒤쪽
(최고·최저, 파생 차·비율)을 절반씩 남기고 가운데를 수치 항목으로 안내한다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from watt_data.query.common import ToolResult
from watt_data.query.frames import Frames
from watt_data.query.judgement import Judgement

from .assembly import Assembled
from .derived import display_unit
from .execution import ExecutedCall
from .refusal_text import refusal_alternative, refusal_reason
from .summary_basis import basis_clauses, formula_clause
from .summary_contribution import CAPACITY_NOTE, conclusion_sentence, reason_sentence
from .summary_format import korean_period, quantity

MAX_SUMMARY_CHARS = 600  # 06 스키마 answer_summary 상한
DAY_UNIT = "일"
MAX_NAME_CHARS = 60
_NAME_DETAIL = re.compile(r"\(.*\)$")
_DATE_LABEL = re.compile(r"\d{4}-\d{2}(-\d{2})?")
_CAVEAT = {
    "UNIT_CORRECTED_2025H1": "단위 보정 구간의 보정값을 썼습니다",
    "ZERO_OR_MISSING_DAYS": "발전량이 영이거나 빠진 날이 있습니다",
    "SHORT_HISTORY_FACILITY": "데이터 기간이 짧은 설비가 있습니다",
    "NO_IRRADIANCE_BEFORE_2024_03": "일사 자료가 없는 기간이 있습니다",
    "NO_WEATHER_2026": "해당 연도 기상 자료가 제공 데이터에 없습니다",
    "ESTIMATED_SETTLEMENT": "정산액은 실제 정산액이 아닌 추정치입니다",
    "CAPACITY_FACTOR_SIMPLE": "이용률은 등록 용량 기준 단순 계산입니다",
    "OUT_OF_SCOPE": "제공 데이터 범위 밖의 요청이 있습니다",
}
# 판정 사유 → 그 사유를 설명하는 caveat. 호출에 붙은 것만 partial 2문장 사유로 쓴다(나머지는 3문장 한계)
_NO_DATA = ("SHORT_HISTORY_FACILITY", "ZERO_OR_MISSING_DAYS")
_NO_METRIC = ("NO_WEATHER_2026", "NO_IRRADIANCE_BEFORE_2024_03")
_REASON_CAVEATS = {
    "item_not_in_data": ("OUT_OF_SCOPE",),
    "period_out_of_range": ("OUT_OF_SCOPE",),
    "period_clipped": ("OUT_OF_SCOPE",),
    "named_facility_no_data": _NO_DATA,
    "metric_not_available": _NO_METRIC,
    "condition_not_available": _NO_METRIC,
    "missing_months": ("ZERO_OR_MISSING_DAYS", *_NO_METRIC),
    "exact_date_no_row": ("ZERO_OR_MISSING_DAYS",),
    "no_valid_values": ("ZERO_OR_MISSING_DAYS",),
}
_NO_FIGURES = {
    "answered": "요청한 정보를 제공 데이터에서 확인했습니다.",
    "partial": "요청 가운데 일부만 제공 데이터에서 확인했습니다.",
}
_GAP_DEFAULT = "요청 가운데 나머지는 제공 데이터에서 계산하지 못했습니다."
_ENDING = "입니다."
_MORE_FIGURES = " 등이며 나머지는 수치 항목에 있습니다."


@dataclass(frozen=True)
class SummaryParts:
    """`head`: 요청 결과 문장(서술기가 다시 쓸 수 있다), `tail`: 계산 기준·결론·사유·데이터 한계(코드가 그대로 둔다)."""

    head: str
    tail: str = ""

    @property
    def text(self) -> str:
        return _join(self.head, self.tail)


def summarize(
    assembled: Assembled,
    executed: Sequence[ExecutedCall],
    judgement: Judgement,
    frames: Frames,
    clauses: Sequence[str] = (),
    supporting: frozenset[int] = frozenset(),
) -> str:
    return summary_parts(assembled, executed, judgement, frames, clauses, supporting).text


def summary_parts(
    assembled: Assembled,
    executed: Sequence[ExecutedCall],
    judgement: Judgement,
    frames: Frames,
    clauses: Sequence[str] = (),
    supporting: frozenset[int] = frozenset(),
) -> SummaryParts:
    """`clauses`: 흐름이 더하는 계산 기준 문구(후속 단계의 경계 동률). `supporting`: 해석 근거로만 쓴 호출의 `executed` 위치(넘치면 일수 다음으로 미룬다)."""
    status, figures, caveats = assembled.status, assembled.figures, assembled.caveats
    analysis = assembled.contribution
    capacity = [CAPACITY_NOTE] if analysis and analysis.capacity_changed and analysis.values else []
    if status == "refused":
        notes = [_CAVEAT[c] for c in caveats if c != "OUT_OF_SCOPE"]  # 범위 밖은 사유 문장이 이미 말한다
        alternative = refusal_alternative(executed, assembled.evidence, frames)
        return SummaryParts("", _join(refusal_reason(executed), alternative, _limits(notes)))
    if status == "partial":
        gaps = _gap_caveats(judgement)
        limits = [_CAVEAT[c] for c in caveats if c not in gaps]
        gap = _gap(gaps) if gaps else reason_sentence(analysis) or _GAP_DEFAULT
        rest = (gap, _limits([*limits, *capacity, *clauses, *basis_clauses(executed)]))
    else:
        conclusion = conclusion_sentence(analysis)
        basis = [*basis_clauses(executed, first=formula_clause(figures)), *clauses]
        second = conclusion or ("; ".join(basis) + "." if basis else "")
        rest = (second, _limits([*(_CAVEAT[c] for c in caveats), *capacity]))
    room = MAX_SUMMARY_CHARS - len(_join(*rest)) - 1
    return SummaryParts(_result(figures, executed, status, room, supporting), _join(*rest))


def _join(*sentences: str) -> str:
    return " ".join(s for s in sentences if s)


def _gap_caveats(judgement: Judgement) -> list[str]:
    gaps = {
        code
        for call in judgement.calls
        for reason in call.reasons
        for code in _REASON_CAVEATS.get(reason, ())
        if code in call.caveats
    }
    return [c for c in judgement.caveats if c in gaps]


def _result(
    figures: Sequence[Mapping[str, Any]],
    executed: Sequence[ExecutedCall],
    status: str,
    room: int,
    supporting: frozenset[int] = frozenset(),
) -> str:
    """`{기간} {설비} {지표} {이름} {값}`. 모든 수치에 같은 기간·설비·지표는 맨 앞에 한 번만 쓴다."""
    if not figures:
        return _NO_FIGURES[status]
    metrics = _call_metrics(executed)
    scopes = [_scope(f, metrics) for f in figures]
    shared = [column[0] if len(set(column)) == 1 else "" for column in zip(*scopes, strict=True)]
    prefix = "".join(f"{x} " for x in shared if x)
    parts = [
        " ".join(
            [
                *(x for x, common in zip(scope, shared, strict=True) if x and not common),
                *_label(figure),
                quantity(figure["value"], display_unit(figure)),
            ]
        )
        for figure, scope in zip(figures, scopes, strict=True)
    ]
    text = ", ".join(parts)
    if len(prefix) + len(text) + len(_ENDING) <= room:
        return f"{prefix}{text}{_ENDING}"
    # 다 못 쓰면 일수(계산 근거)와 해석 근거 값을 먼저 수치 항목으로 미뤄 물은 값을 남긴다
    calls = _call_indexes(executed)
    kept = [
        (p, f)
        for p, f in zip(parts, figures, strict=True)
        if f["unit"] != DAY_UNIT and calls[f["source_ref"]] not in supporting
    ] or list(zip(parts, figures, strict=True))
    # 그래도 넘치면 설비 내역 줄(이름이 설비 ID인 줄)을 미루고 나머지를 남긴다. 나머지가 없으면 그대로 둔다
    totals = [p for p, f in kept if not f.get("facility_id") or f["name"] != f["facility_id"]]
    values = [p for p, _ in kept]
    if totals and len(prefix) + len(", ".join(values)) + len(_ENDING) > room:
        values = totals
    return f"{prefix}{', '.join(_ends_within(values, room - len(prefix) - len(_MORE_FIGURES)))}{_MORE_FIGURES}"


def _ends_within(parts: Sequence[str], room: int) -> list[str]:
    """앞쪽과 뒤쪽을 절반씩 고른다. 순서는 유지한다. 길이가 남으면 앞쪽에 더 준다."""
    tail: list[str] = []
    used = 0
    for part in reversed(parts[1:]):
        if used + len(part) + 2 > room // 2:
            break
        tail.insert(0, part)
        used += len(part) + 2
    head: list[str] = []
    for part in parts[: len(parts) - len(tail)]:
        if head and used + len(part) + 2 > room:
            break
        head.append(part)
        used += len(part) + 2
    return [*head, *tail]


def _call_metrics(executed: Sequence[ExecutedCall]) -> list[str]:
    """evidence 줄마다 그 줄을 낸 호출의 지표. figure `source_ref`로 찾는다(조립과 같은 순서)."""
    metrics: list[str] = []
    for item in executed:
        if isinstance(item.result, ToolResult):
            names = item.result.usage.metrics
            metrics += [names[0] if names else ""] * len(item.result.evidence)  # 조건 호출은 대상 지표가 앞이다
    return metrics


def _call_indexes(executed: Sequence[ExecutedCall]) -> list[int]:
    """evidence 줄마다 그 줄을 낸 호출의 `executed` 위치(`_call_metrics`와 같은 순서)."""
    return [i for i, item in enumerate(executed) if isinstance(item.result, ToolResult) for _ in item.result.evidence]


def _scope(figure: Mapping[str, Any], metrics: Sequence[str]) -> tuple[str, str, str]:
    start, end = figure.get("period_start"), figure.get("period_end")
    period = korean_period(date.fromisoformat(start), date.fromisoformat(end)) if start and end else ""
    metric = metrics[figure["source_ref"]] if figure["unit"] != DAY_UNIT else ""
    return period, figure.get("facility_id") or "", "" if metric in figure["name"] else metric


def _label(figure: Mapping[str, Any]) -> list[str]:
    """figure 이름에서 기간·설비로 이미 말한 부분을 뺀다(순위 줄 이름은 날짜나 설비 ID 자체다)."""
    name = figure["name"].replace(figure.get("facility_id") or "\0", "").strip()
    if (
        len(name) > MAX_NAME_CHARS
    ):  # 파생 수치 이름은 양쪽 기간·설비를 다 적어 길다. 값은 남기고 범위는 수치 항목에 둔다
        name = _NAME_DETAIL.sub("", name)
    return [] if not name or _DATE_LABEL.fullmatch(name) else [name]


def _gap(caveats: Sequence[str]) -> str:
    return f"제공하지 못한 부분의 사유: {', '.join(_CAVEAT[c] for c in caveats)}." if caveats else _GAP_DEFAULT


def _limits(phrases: Sequence[str]) -> str:
    return f"데이터 한계: {', '.join(phrases)}." if phrases else ""
