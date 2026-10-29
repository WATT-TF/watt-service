"""Small, deterministic CSV access layer used by the calculation oracle."""

from __future__ import annotations

import csv
import math
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import Any


def read_csv(path: str | Path) -> list[dict[str, str]]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _norm(value: object) -> str:
    return "".join(ch.casefold() for ch in str(value) if ch.isalnum())


def column(rows: list[dict[str, str]], *names: str, index: int | None = None) -> str:
    if not rows:
        raise ValueError("empty dataset")
    keys = list(rows[0])
    wanted = [_norm(name) for name in names if name]
    for key in keys:
        if _norm(key) in wanted:
            return key
    for key in keys:
        normal = _norm(key)
        if any(token and (token in normal or normal in token) for token in wanted):
            return key
    if index is not None and 0 <= index < len(keys):
        return keys[index]
    raise KeyError(f"missing column: {names}")


def value(row: dict[str, str], key: str, default: Any = None) -> Any:
    raw = row.get(key, "")
    return default if raw is None or str(raw).strip() == "" else raw


def number(row: dict[str, str], key: str, default: float | None = None) -> float | None:
    """숫자 값. 빈 값·숫자가 아닌 값·NaN·무한대는 `default`(결측)로 돌려준다.

    `float("NaN")`은 예외 없이 NaN이 되어 합계·평균·최댓값을 망가뜨리므로(NaN은 자기 자신과도 같지 않다)
    값이 없는 것과 똑같이 다룬다. 결측은 0으로 채우지 않고 각 도구가 빼서 센다.
    """
    raw = value(row, key)
    if raw is None:
        return default
    try:
        parsed = float(str(raw).replace(",", "").strip())
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def date_filter(
    rows: Iterable[dict[str, str]], date_key: str, start: str | date | None = None, end: str | date | None = None
) -> list[dict[str, str]]:
    """Return rows in the closed ``[start, end]`` interval."""
    lo = start.isoformat() if isinstance(start, date) else str(start) if start else None
    hi = end.isoformat() if isinstance(end, date) else str(end) if end else None
    return [
        row
        for row in rows
        if (not lo or str(row.get(date_key, "")) >= lo) and (not hi or str(row.get(date_key, "")) <= hi)
    ]
