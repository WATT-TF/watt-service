"""Write the per-model submission set of the model comparison (P2-A03).

    uv run python -m watt_ai.eval.model_compare_export --runs out/p2a03 \
        --meta out/p2a03/meta.json --dest out/p2a03-submit

For each ``<runs>/<slug>/run-<n>.json`` written by ``model_compare_run``:
``<dest>/<slug>/run-<n>/<query_id>.json`` (answer bytes as the run left them, from the
report's ``answer_file.raw``), ``logs/run.jsonl`` and ``report.json``.  Per model,
``model.json`` records what the mentor asked (2026-11-04): Ollama tag and ``ollama list``
ID, GGUF sha256 of every ``FROM`` blob, the Modelfile source, and the base tag ID.
Exit codes: 0 written, 2 input missing, 4 destination already exists.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from .run_item import ROOT

BLOB_SHA = re.compile(r"sha256-([0-9a-f]{64})")


def answer_files(report: dict[str, Any]) -> dict[str, str]:
    """query_id → answer text. Items without an answer file are left out (the log says why)."""
    files = {}
    for item in report["items"]:
        raw = (item.get("answer_file") or {}).get("raw")
        if isinstance(raw, str):
            files[f"{item['query_id']}.json"] = raw
    return files


def from_blob_sha256(modelfile: str) -> list[str]:
    """``ollama show --modelfile`` → sha256 of each ``FROM`` blob (a blob is named by its content hash)."""
    return [m.group(1) for line in modelfile.splitlines() if line.startswith("FROM ") for m in BLOB_SHA.finditer(line)]


def _out(*args: str) -> str:
    return subprocess.run(args, capture_output=True, text=True, check=False).stdout


def _ollama_id(tag: str) -> str | None:
    rows = [line.split() for line in _out("ollama", "list").splitlines()[1:]]
    return next((row[1] for row in rows if row and row[0] == tag), None)


def _source(value: str | None) -> str | None:
    """meta ``modelfile``: 저장소 경로면 파일 원문, 아니면 적힌 원문 그대로."""
    if not value:
        return None
    path = ROOT / value
    return path.read_text(encoding="utf-8") if path.is_file() else value


def identity(tag: str, meta: dict[str, str]) -> dict[str, Any]:
    shown = _out("ollama", "show", tag, "--modelfile")
    base = meta.get("base_tag")
    return {
        "tag": tag,
        "ollama_id": _ollama_id(tag),
        "gguf_sha256": from_blob_sha256(shown),
        "modelfile_source": _source(meta.get("modelfile")),
        "modelfile_source_path": meta.get("modelfile") if meta.get("modelfile", "").endswith("Modelfile") else None,
        "base_tag": base,
        # 원본 태그를 지운 PC에서는 meta에 적은 기록값(출처 포함)을 쓴다
        "base_ollama_id": (_ollama_id(base) if base else None) or meta.get("base_ollama_id"),
        "ollama_show_modelfile": shown,
        **{key: meta[key] for key in ("role", "quant", "thinking") if key in meta},
    }


def export_run(report_path: Path, dest: Path) -> int:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    (dest / "logs").mkdir(parents=True)
    files = answer_files(report)
    for name, raw in files.items():
        (dest / name).write_text(raw, encoding="utf-8")
    shutil.copyfile(report_path.with_suffix(".run.jsonl"), dest / "logs" / "run.jsonl")
    shutil.copyfile(report_path, dest / "report.json")
    return len(files)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=Path, required=True, help="model_compare_run 결과 폴더")
    parser.add_argument("--meta", type=Path, required=True)
    parser.add_argument("--dest", type=Path, required=True, help="제출 묶음 폴더(없어야 한다)")
    args = parser.parse_args(argv)
    if args.dest.exists():
        print(json.dumps({"error_code": "output_exists", "message": str(args.dest)}), file=sys.stderr)
        return 4
    try:
        meta = json.loads(args.meta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"error_code": "invalid_input", "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    for serving_path in sorted(args.runs.glob("*/run-*.serving.json")):
        tag = json.loads(serving_path.read_text(encoding="utf-8"))["tag"]
        report_path = serving_path.with_name(serving_path.name.replace(".serving.json", ".json"))
        folder = args.dest / serving_path.parent.name
        count = export_run(report_path, folder / report_path.stem)
        model_path = folder / "model.json"
        if not model_path.exists():
            model_path.write_text(
                json.dumps(identity(tag, meta.get(tag, {})), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        print(f"{tag} {report_path.stem}: 답 {count}개", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
