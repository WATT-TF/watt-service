"""Data-period boundary dates a summary may cite (DEC-20261028-04 보완 7, team policy).

DEC-04 §4 lets an alternative period be traced to data-period metadata, and the
team adds metric availability boundaries (the first day with irradiance).  Which
boundaries one answer may cite:

- the common support span (first and last day of 01): always, because the
  ``refuse`` tool writes no evidence;
- a facility's data span: only for facilities named in that answer's evidence filters;
- a column's availability span: only for columns listed in that answer's evidence
  ``columns`` for that file.  Allowing every boundary in the data would let a
  generation-only answer cite the irradiance start date.

Spans are computed from the provided files, never listed in code.  A column span
is the first and last day with a value, clipped to the common span.  A sparse
column (values on fewer than half of the days in that span, such as snow depth,
where a blank means "no record") makes no boundary.  Each boundary also admits
its outer neighbour: a spec 07 challenge item writes the irradiance limit as "2024-03-06 이전".
"""

from __future__ import annotations

import csv
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from watt_data.paths import ProvidedDataError, provided_files

from .score_match import FACILITY

DATE_COLUMN, FACILITY_COLUMN = "일자", "설비ID"
DENSE_SHARE = 0.5
BLANK = frozenset({"", "nan", "none", "null", "na"})

Span = tuple[str, str]


@dataclass(frozen=True)
class DataSpans:
    common: Span
    facilities: Mapping[str, Span] = field(default_factory=dict)
    # (파일 번호, 열 이름) → 값이 있는 기간(공통 지원 기간으로 자름)
    columns: Mapping[tuple[str, str], Span] = field(default_factory=dict)


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _blank(value: str | None) -> bool:
    return (value or "").strip().lower() in BLANK


def _days(span: Span) -> int:
    return (date.fromisoformat(span[1]) - date.fromisoformat(span[0])).days + 1


def _column_spans(rows: list[dict[str, str]], common: Span) -> dict[str, Span]:
    spans: dict[str, Span] = {}
    if not rows or DATE_COLUMN not in rows[0]:
        return spans
    for column in rows[0]:
        if column in (DATE_COLUMN, FACILITY_COLUMN):
            continue
        days = sorted(
            {r[DATE_COLUMN] for r in rows if common[0] <= r[DATE_COLUMN] <= common[1] and not _blank(r[column])}
        )
        if days and len(days) >= DENSE_SHARE * _days((days[0], days[-1])):
            spans[column] = (days[0], days[-1])
    return spans


def load_spans(files: Mapping[str, Path]) -> DataSpans:
    """``files``: 제공 파일 번호 → 경로(`watt_data.paths.provided_files`). 01은 반드시 있어야 한다."""
    generation = _rows(files["01"])
    days = [r[DATE_COLUMN] for r in generation]
    common = (min(days), max(days))
    facilities: dict[str, Span] = {}
    for row in generation:
        start, end = facilities.get(row[FACILITY_COLUMN], (row[DATE_COLUMN], row[DATE_COLUMN]))
        facilities[row[FACILITY_COLUMN]] = (min(start, row[DATE_COLUMN]), max(end, row[DATE_COLUMN]))
    columns: dict[tuple[str, str], Span] = {}
    for prefix, path in sorted(files.items()):
        rows = generation if prefix == "01" else _rows(path)
        columns.update({(prefix, column): span for column, span in _column_spans(rows, common).items()})
    return DataSpans(common, facilities, columns)


def _edges(span: Span) -> set[str]:
    """경계 날짜와 바깥 이웃 날짜("2024-03-07부터" = "2024-03-06 이전은 없음")."""
    start, end = date.fromisoformat(span[0]), date.fromisoformat(span[1])
    return {d.isoformat() for d in (start, start - timedelta(days=1), end, end + timedelta(days=1))}


def boundary_dates(answer: dict[str, Any], spans: DataSpans) -> set[str]:
    """이 답이 인용해도 되는 데이터 기간 경계 날짜(위 모듈 설명의 세 가지)."""
    raw = answer.get("evidence")
    evidence = [e for e in raw if isinstance(e, dict)] if isinstance(raw, list) else []
    dates = _edges(spans.common)
    filters = " ".join(e["filter"] for e in evidence if isinstance(e.get("filter"), str))
    for facility in set(FACILITY.findall(filters)) & set(spans.facilities):
        dates |= _edges(spans.facilities[facility])
    for entry in evidence:
        source, columns = entry.get("source_file"), entry.get("columns")
        if not isinstance(source, str) or not isinstance(columns, list):
            continue
        for column in columns:
            span = spans.columns.get((source[:2], column)) if isinstance(column, str) else None
            if span:
                dates |= _edges(span)
    return dates


def local_spans() -> DataSpans | None:
    """이 컴퓨터의 제공 파일로 계산한 경계. 파일이 없거나 읽을 수 없으면 None(경계 날짜는 추적하지 않는다)."""
    try:
        return load_spans(provided_files())
    except (ProvidedDataError, OSError, KeyError, ValueError):
        return None


def describe(spans: DataSpans | None) -> dict[str, Any]:
    """리포트에 남기는 요약(경계를 썼는지, 공통 지원 기간, 계산한 설비·열 수)."""
    if spans is None:
        return {"available": False}
    return {
        "available": True,
        "common": list(spans.common),
        "facilities": len(spans.facilities),
        "columns": len(spans.columns),
    }
