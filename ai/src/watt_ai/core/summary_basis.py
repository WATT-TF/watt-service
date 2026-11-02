"""요약의 계산 기준 절: 도구 결과 → 산식·누락 설비·조건·포함 설비·관측 기준·도구 안내(`notes`).

DEC-20261028-04가 요약에 적게 한 내용을 모은다(누락 설비 보완 8, 관측된 유효 데이터 기준 1절, 포함 설비 2절, 적설 회신).
절은 중요한 순서로 내고, 길이 상한을 넘는 절은 건너뛴다(자세한 값은 수치·근거 항목에 남는다).
행 수는 숫자 추적 대상이 아니라 쓰지 않는다. 숫자가 든 산식·안내는 추적이 끊기므로 옮기지 않는다.
설비 ID와 조건 임계값은 evidence filter에 있는 값이라 추적된다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from watt_data.query.common import ToolResult, ValueRow

from .execution import ExecutedCall

MAX_BASIS_CHARS = 200
MAX_FORMULA_CHARS = 120
_FORMULA_ELSEWHERE = "산식·적용 조건: 수치·근거 항목 참고"
_OBSERVED_ONLY = "관측된 유효 데이터 기준"
_EXTREME_WORDS = ("최고", "최저", "최댓값", "최솟값")


def basis_clauses(executed: Sequence[ExecutedCall], *, first: Sequence[str] = ()) -> list[str]:
    """`first`(산식 절)를 맨 앞에 두고 길이 상한 안에서 절을 고른다."""
    results = [item.result for item in executed if isinstance(item.result, ToolResult)]
    candidates = [
        *first,
        *_missing(results),
        *_conditions(executed),
        *_included(results),
        *_observed(results),
        *_notes(results),
    ]
    clauses: list[str] = []
    for clause in dict.fromkeys(candidates):
        if sum(len(c) + 2 for c in clauses) + len(clause) <= MAX_BASIS_CHARS:
            clauses.append(clause)
    return clauses


def _has_digit(text: str) -> bool:
    return any(c.isdigit() for c in text)


def formula_clause(figures: Sequence[Mapping[str, Any]]) -> list[str]:
    formulas = {f["formula"] for f in figures}
    if not formulas:
        return []
    formula = formulas.pop() if len(formulas) == 1 else ""
    if not formula or _has_digit(formula) or len(formula) > MAX_FORMULA_CHARS:
        return [_FORMULA_ELSEWHERE]
    return [f"산식: {formula}"]


def _ids(label: str, facilities: Iterable[str]) -> list[str]:
    unique = list(dict.fromkeys(facilities))
    return [f"{label}: {', '.join(unique)}"] if unique else []


def _missing(results: Sequence[ToolResult]) -> list[str]:
    return _ids("행이 없는 날이 있는 설비", (f for r in results for row in r.values for f in row.missing_facilities))


def _included(results: Sequence[ToolResult]) -> list[str]:
    used = list(dict.fromkeys(f for r in results for f in r.usage.used_facilities or ()))
    return _ids("포함 설비", used) if len(used) > 1 else []


def _conditions(executed: Sequence[ExecutedCall]) -> list[str]:
    clauses = []
    for item in executed:
        args = item.call.args
        if isinstance(item.result, ToolResult) and all(
            k in args for k in ("condition_metric", "operator", "threshold")
        ):
            clauses.append(f"조건: {args['condition_metric']} {args['operator']} {args['threshold']}")
    return clauses


def _observed(results: Sequence[ToolResult]) -> list[str]:
    picked = any(
        row.value is not None and (_day_rank(row) or any(w in row.label for w in _EXTREME_WORDS))
        for r in results
        for row in r.values
    )
    return [_OBSERVED_ONLY] if picked else []


def _day_rank(row: ValueRow) -> bool:
    """날짜 순위 행. 설비 순위 행(기간 합계)은 고른 날이 아니라 관측 기준을 밝힐 일이 아니다."""
    return row.rank is not None and row.period_start is not None and row.period_start == row.period_end


def _notes(results: Sequence[ToolResult]) -> list[str]:
    return [note for r in results for note in r.notes if not _has_digit(note)]
