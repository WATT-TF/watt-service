"""Per-question rows of the model comparison (P2-A03, mentor 2026-11-04).

For each required item and each run: numeric match, status, caveats, schema first pass,
latency — taken from the scorer's per-item judgements, never recomputed.  Rendered as one
table per question with a row per model; two runs that agree are shown once, otherwise
``run1 / run2``.
"""

from __future__ import annotations

from typing import Any

NUMERIC_LABELS = {"pass": "일치", "fail": "불일치", "review": "확인 필요"}
LIMIT_LABELS = {"pass": "O", "fail": "X"}


def item_rows(scored: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for item in scored["items"]:
        numeric, limit, latency = item["numeric"], item["limit"], item["latency"]
        rows.append(
            {
                "query_id": item["query_id"],
                "numeric": "-" if numeric is None else NUMERIC_LABELS.get(numeric["verdict"], numeric["verdict"]),
                "status": item["actual_status"] or item["answer_state"],
                "expected_status": item["expected_status"],
                "caveats": limit["caveats"],
                "limit": LIMIT_LABELS.get(limit["verdict"], limit["verdict"]),
                "limit_reasons": limit["reasons"],
                "schema_first": bool(item["schema"]["first_pass"]),
                "latency_s": None if latency["ms"] is None else round(latency["ms"] / 1000, 1),
            }
        )
    return rows


def _join(values: list[str]) -> str:
    return values[0] if len(set(values)) == 1 else " / ".join(values)


def _cells(runs: list[dict[str, Any]]) -> list[str]:
    caveats = [", ".join(row["caveats"]) or "없음" for row in runs]
    limits = [row["limit"] + (f" ({'; '.join(row['limit_reasons'])})" if row["limit_reasons"] else "") for row in runs]
    return [
        _join([row["numeric"] for row in runs]),
        _join([row["status"] for row in runs]),
        _join(caveats),
        _join(limits),
        _join(["O" if row["schema_first"] else "X" for row in runs]),
        " / ".join("-" if row["latency_s"] is None else f"{row['latency_s']:.1f}" for row in runs),
    ]


def render_items(rows: list[dict[str, Any]], meta: dict[str, dict[str, str]]) -> str:
    """rows = model_compare_table 행(``items`` 포함). 태그 순서는 처음 나온 순서."""
    by_tag: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_tag.setdefault(row["tag"], []).append(row)
    query_ids = [item["query_id"] for item in rows[0]["items"]] if rows else []
    out = ["## 문항별 (필수 13건, 회차가 다르면 `1회 / 2회`)", ""]
    for query_id in query_ids:
        expected = next(item["expected_status"] for item in rows[0]["items"] if item["query_id"] == query_id)
        out += [
            f"### {query_id} (기대 status {expected})",
            "",
            "| 모델(Ollama 태그) | 구분 | 수치 일치 | status | caveat | 한계 판정 | 스키마 1차 | 응답(s) |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for tag, runs in by_tag.items():
            items = [next(i for i in run["items"] if i["query_id"] == query_id) for run in runs]
            role = meta.get(tag, {}).get("role", "")
            out.append(f"| `{tag}` | {role} | " + " | ".join(_cells(items)) + " |")
        out.append("")
    return "\n".join(out)
