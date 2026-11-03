"""문항 결과 → 유형별 통과율·예비 경로 비중 리포트(JSON)와 마크다운 표. 여러 실행 비교 표도 만든다."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from typing import Any


def _rate(n: int, total: int) -> float | None:
    return round(n / total, 4) if total else None


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    passed = sum(r["passed"] for r in rows)
    fallback = sum(r["fallback"] for r in rows)
    latencies = [r["latency_ms"] for r in rows]
    return {
        "n": total,
        "passed": passed,
        "pass_rate": _rate(passed, total),
        "fallback": fallback,
        "fallback_rate": _rate(fallback, total),
        "reasons": dict(sorted(Counter(r["reason"] for r in rows if not r["passed"]).items())),
        "fallback_reasons": dict(sorted(Counter(r["fallback_reason"] for r in rows if r["fallback_reason"]).items())),
        "avg_latency_ms": round(sum(latencies) / total) if total else None,
    }


def _by(rows: Sequence[Mapping[str, Any]], key: str) -> dict[str, Any]:
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        value = row[key]
        groups["+".join(value) if isinstance(value, list) else value].append(row)
    return {name: summarize(groups[name]) for name in sorted(groups)}


def build_report(rows: Sequence[Mapping[str, Any]], meta: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "meta": {
            **meta,
            "recorded_models": sorted({r["model"] for r in rows}),
            "recorded_prompt_versions": sorted({r["prompt_version"] for r in rows}),
        },
        "overall": summarize(rows),
        "by_group": _by(rows, "group"),
        "by_holdout": _by(rows, "holdout"),
        "items": list(rows),
    }


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.1f}%"


def to_markdown(report: Mapping[str, Any]) -> str:
    meta = report["meta"]
    lines = [
        f"모델 {', '.join(meta['recorded_models'])} · 프롬프트 {', '.join(meta['recorded_prompt_versions'])} · "
        f"eval_seed {meta.get('eval_seed')} · 커밋 {meta.get('commit', '-')}",
        "",
        "| 유형 | 문항 | 통과 | 통과율 | 예비 경로 | 실패 사유 |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for name, s in [*report["by_group"].items(), ("**전체**", report["overall"])]:
        reasons = ", ".join(f"{k} {v}" for k, v in s["reasons"].items()) or "-"
        lines.append(
            f"| {name} | {s['n']} | {s['passed']} | {_pct(s['pass_rate'])} | {_pct(s['fallback_rate'])} | {reasons} |"
        )
    return "\n".join(lines) + "\n"


def compare_markdown(reports: Sequence[tuple[str, Mapping[str, Any]]]) -> str:
    """실행마다 유형별 통과율(예비 경로 비중) 한 열."""
    groups = sorted({g for _, r in reports for g in r["by_group"]})
    head = "| 유형 | " + " | ".join(label for label, _ in reports) + " |"
    lines = [head, "|---|" + "---:|" * len(reports)]
    for name in [*groups, None]:
        cells = []
        for _, r in reports:
            s = r["overall"] if name is None else r["by_group"].get(name)
            cells.append("-" if s is None else f"{_pct(s['pass_rate'])} ({_pct(s['fallback_rate'])})")
        lines.append(f"| {name or '**전체**'} | " + " | ".join(cells) + " |")
    return "\n".join([*lines, "", "칸 = 통과율 (예비 경로 비중)"]) + "\n"
