"""Join scorer results with serving records into one model comparison table (P2-A03).

    uv run python -m watt_ai.eval.model_compare_table --score out/p2a03/score.json \
        --meta out/p2a03/meta.json --out out/p2a03/compare

Inputs are files ``model_compare_run`` and ``score`` already wrote; nothing is re-run.
Accuracy and latency come from the scorer (required items only).  This module adds
serving facts (VRAM peak over idle, ``ollama ps`` CPU/GPU split) and planning path
counts (replans, fallback) over the same required items from ``*.run.jsonl``.
``--meta`` maps a tag to labels the runs cannot record (role, thinking).
Exit codes: 0 written, 2 input missing, 4 output already exists.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from .model_compare_items import item_rows, render_items

PS_PROCESSOR_MARKERS = ("GPU", "CPU")


def vram_peak_mib(csv_text: str) -> int | None:
    """``timestamp, memory.used`` rows → max memory.used. Non-numeric rows are skipped."""
    values = []
    for row in csv.reader(csv_text.splitlines()):
        if len(row) >= 2 and row[-1].strip().isdigit():
            values.append(int(row[-1].strip()))
    return max(values) if values else None


def processor_split(samples: list[dict[str, Any]], tag: str) -> str | None:
    """Most frequent PROCESSOR value of ``tag`` in ``ollama ps`` samples (e.g. ``31%/69% CPU/GPU``)."""
    seen: Counter[str] = Counter()
    for sample in samples:
        for line in sample["ollama_ps"].splitlines()[1:]:
            cells = [cell.strip() for cell in line.split("  ") if cell.strip()]
            if cells and cells[0] == tag:
                seen.update(cell for cell in cells if cell.endswith(PS_PROCESSOR_MARKERS) and "%" in cell)
    return seen.most_common(1)[0][0] if seen else None


def path_counts(log_lines: list[dict[str, Any]], query_ids: set[str]) -> dict[str, int]:
    """Planning path counts over ``query_ids``: items with a replan, items that used the fallback."""
    rows = [row for row in log_lines if row.get("query_id") in query_ids]
    return {
        "logged": len(rows),
        "replanned": sum(bool(row.get("replans")) for row in rows),
        "fallback": sum(row.get("plan_source") == "rules" or bool(row.get("fallback_reason")) for row in rows),
        "mean_llm_ms": round(sum(row.get("llm_latency_ms") or 0 for row in rows) / len(rows)) if rows else 0,
    }


def run_row(scored: dict[str, Any], serving: dict[str, Any], vram_peak: int | None, paths: dict[str, int]):
    m = scored["metrics"]
    idle = serving.get("idle_gpu_mib")
    return {
        "tag": serving["tag"],
        "tag_id": serving.get("tag_id"),
        "report": scored["report"]["path"],
        "comparable": scored["comparable"],
        "issues": scored["issues"],
        "git_commit": scored["environment"]["git_commit"],
        "recorded_models": scored["environment"]["recorded_models"]["by_model"],
        "numeric": f"{m['numeric']['pass']}/{m['numeric']['total']}" + _review(m["numeric"]),
        "limit": f"{m['limit']['pass']}/{m['limit']['total']}",
        "refusal": f"{m['refusal']['auto_ok_manual_pending']}/{m['refusal']['total']}",
        "over_refusals": len(m["refusal"]["over_refusals"]),
        "schema_first": f"{m['schema']['first_pass']}/{m['schema']['total']}",
        "mean_latency_s": None if m["latency"]["mean_ms"] is None else round(m["latency"]["mean_ms"] / 1000, 1),
        "failed": m["latency"]["aux"]["failed"],
        "mean_llm_s": round(paths["mean_llm_ms"] / 1000, 1),
        "replanned": paths["replanned"],
        "fallback": paths["fallback"],
        "vram_mib": None if vram_peak is None or idle is None else vram_peak - idle,
        "processor": processor_split(serving.get("ollama_ps_samples", []), serving["tag"]),
        "ollama_version": serving.get("ollama_version"),
        "gpu": serving.get("gpu"),
        "ollama_server_env": serving.get("ollama_server_env"),
    }


def _gpu_short(gpu: str | None) -> str:
    """``NVIDIA GeForce RTX 4060 Laptop GPU, 8188 MiB`` → ``RTX 4060 Laptop GPU 8GB``."""
    if not gpu:
        return "-"
    name, _, memory = gpu.partition(",")
    mib = memory.strip().split()[0] if memory.strip() else ""
    size = f" {round(int(mib) / 1024)}GB" if mib.isdigit() else ""
    return name.replace("NVIDIA GeForce ", "").strip() + size


def _latency(row: dict[str, Any]) -> str:
    """채점기 평균(답이 나온 문항만). 답 없는 문항이 있으면 몇 건을 뺐는지 붙인다."""
    if row["mean_latency_s"] is None:
        return "-"
    return f"{row['mean_latency_s']:.1f}" + (f" (답 없음 {row['failed']}건 제외)" if row["failed"] else "")


def _review(metric: dict[str, Any]) -> str:
    return f" (+확인 {metric['review']})" if metric.get("review") else ""


COLUMNS = (
    ("모델", lambda r, meta: f"`{r['tag']}`"),
    ("구분", lambda r, meta: meta.get("role", "")),
    ("구성", lambda r, meta: "계획=이 모델, 답변=템플릿"),
    ("서빙 환경", lambda r, meta: f"{_gpu_short(r['gpu'])} · Ollama {r['ollama_version']} · {meta.get('quant', '-')}"),
    ("thinking", lambda r, meta: meta.get("thinking", "")),
    ("적재 CPU/GPU", lambda r, meta: r["processor"] or "-"),
    ("VRAM(MiB)", lambda r, meta: "-" if r["vram_mib"] is None else str(r["vram_mib"])),
    ("수치 정확", lambda r, meta: r["numeric"]),
    ("한계 명시", lambda r, meta: r["limit"]),
    ("거부", lambda r, meta: r["refusal"] + (f" (과잉 {r['over_refusals']})" if r["over_refusals"] else "")),
    ("스키마 1차", lambda r, meta: r["schema_first"]),
    ("평균 응답(s)", lambda r, meta: _latency(r)),
    ("계획 LLM(s, 13건)", lambda r, meta: f"{r['mean_llm_s']:.1f}"),
    ("재계획·예비", lambda r, meta: f"{r['replanned']}·{r['fallback']}"),
    ("비교", lambda r, meta: "O" if r["comparable"] else "X " + ",".join(r["issues"])),
)


def render(rows: list[dict[str, Any]], meta: dict[str, dict[str, str]]) -> str:
    head = "| 회 | " + " | ".join(name for name, _ in COLUMNS) + " |"
    lines = [head, "|" + "---|" * (len(COLUMNS) + 1)]
    for row in rows:
        cells = [cell(row, meta.get(row["tag"], {})) for _, cell in COLUMNS]
        lines.append(f"| {row['run']} | " + " | ".join(cells) + " |")
    first = rows[0] if rows else {}
    env = (
        f"- 환경: {first.get('gpu')} · Ollama {first.get('ollama_version')} · "
        f"서버 설정 {first.get('ollama_server_env')} · 커밋 {sorted({r['git_commit'] for r in rows})}"
    )
    note = (
        "- 수치 정확·한계·거부·스키마·평균 응답은 `score`(P1-A09) 필수 13건 값. "
        "재계획·예비는 같은 13건 중 재계획한 문항·예비 경로(규칙)로 간 문항 수. "
        "VRAM은 실행 중 GPU 전체 최댓값 − 실행 전 기준값. 적재는 `ollama ps` 최빈값"
    )
    return "\n".join([*lines, "", env, note, "", render_items(rows, meta)])


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def build(score: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for scored in score["runs"]:
        report = Path(scored["report"]["path"])
        serving = _load_json(report.with_suffix(".serving.json"))
        vram_path, log_path = report.with_suffix(".vram.csv"), report.with_suffix(".run.jsonl")
        vram = vram_peak_mib(vram_path.read_text(encoding="utf-8")) if vram_path.exists() else None
        logs = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        query_ids = {item["query_id"] for item in scored["items"]}
        row = run_row(scored, serving, vram, path_counts(logs, query_ids))
        rows.append({**row, "run": report.stem.removeprefix("run-"), "items": item_rows(scored)})
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--score", type=Path, required=True, help="score.py 출력 JSON(비교 리포트 전부)")
    parser.add_argument("--meta", type=Path, help='{"<tag>": {"role": "...", "thinking": "..."}}')
    parser.add_argument("--out", type=Path, required=True, help="출력 경로(확장자 없이). .json과 .md")
    args = parser.parse_args(argv)
    try:
        rows = build(_load_json(args.score))
        meta = _load_json(args.meta) if args.meta else {}
    except (OSError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"error_code": "invalid_input", "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    json_path, md_path = Path(f"{args.out}.json"), Path(f"{args.out}.md")
    if json_path.exists() or md_path.exists():
        print(json.dumps({"error_code": "output_exists", "message": str(json_path)}), file=sys.stderr)
        return 4
    json_path.write_text(json.dumps({"rows": rows, "meta": meta}, ensure_ascii=False, indent=2) + "\n", "utf-8")
    md_path.write_text(render(rows, meta), encoding="utf-8")
    print(f"→ {json_path} · {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
