"""Run the public 20 once per (model tag, repeat) on one Ollama host and record serving facts (P2-A03).

    LLM_BASE_URL=http://localhost:11434/v1 uv run python -m watt_ai.eval.model_compare_run \
        --tags watt-a:tag watt-b:tag --runs 2 --out out/p2a03

For each tag: unload every model, read the idle GPU memory, then for each repeat sample
``nvidia-smi`` (whole GPU; WSL has no per-process value) and ``ollama ps`` while
``run_public`` runs with only ``LLM_MODEL`` changed.  Writes under ``<out>/<slug>/``:
``run-<n>.json`` (+ ``.run.jsonl``), ``run-<n>.vram.csv``, ``run-<n>.serving.json``.
The grading path is not touched; this is the comparison harness only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .run_item import ROOT

# 비교 조건: 역할별 모델·서술 모델은 비우고 LLM_MODEL만 바꾼다(DEC-20261102-02 최종 비교 구성)
BLANK_ROLE_VARS = ("LLM_TOOL_MODEL", "LLM_COMPOSER_MODEL", "LLM_VERIFIER_MODEL")
OLLAMA_SERVER_VARS = ("OLLAMA_FLASH_ATTENTION", "OLLAMA_KV_CACHE_TYPE", "OLLAMA_NUM_PARALLEL")
PS_INTERVAL_S = 5.0


def slug(tag: str) -> str:
    return re.sub(r"[^A-Za-z0-9.]+", "-", tag).strip("-")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _out(*args: str) -> str:
    return subprocess.run(args, capture_output=True, text=True, check=False).stdout.strip()


def _gpu_used_mib() -> int | None:
    text = _out("nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits")
    return int(text.splitlines()[0]) if text and text.splitlines()[0].isdigit() else None


def _loaded() -> list[str]:
    lines = _out("ollama", "ps").splitlines()[1:]
    return [line.split()[0] for line in lines if line.strip()]


def _unload_all() -> None:
    for name in _loaded():
        subprocess.run(["ollama", "stop", name], capture_output=True, check=False)
    for _ in range(30):
        if not _loaded():
            return
        time.sleep(1)


def _poll_ps(stop: threading.Event, rows: list[dict[str, Any]]) -> None:
    while not stop.wait(PS_INTERVAL_S):
        text = _out("ollama", "ps")
        if len(text.splitlines()) > 1:
            rows.append({"ts": _now(), "ollama_ps": text})


def _run_env(tag: str) -> dict[str, str]:
    env = dict(os.environ, LLM_MODEL=tag, LLM_TEMPERATURE="0")
    env.update({name: "" for name in BLANK_ROLE_VARS})
    return env


def run_once(tag: str, report: Path, idle_mib: int | None) -> dict[str, Any]:
    vram_path = report.with_suffix(".vram.csv")
    ps_rows: list[dict[str, Any]] = []
    stop = threading.Event()
    poller = threading.Thread(target=_poll_ps, args=(stop, ps_rows), daemon=True)
    with vram_path.open("w", encoding="utf-8") as vram:
        smi = subprocess.Popen(
            ["nvidia-smi", "--query-gpu=timestamp,memory.used", "--format=csv,noheader,nounits", "-lms", "500"],
            stdout=vram,
        )
        poller.start()
        started = time.monotonic()
        try:
            code = subprocess.run(
                [sys.executable, "-m", "watt_ai.eval.run_public", "--report", str(report)],
                cwd=ROOT,
                env=_run_env(tag),
                check=False,
            ).returncode
        finally:
            stop.set()
            smi.terminate()
            smi.wait()
            poller.join()
    return {
        "tag": tag,
        "report": report.name,
        "exit_code": code,
        "wall_s": round(time.monotonic() - started, 1),
        "idle_gpu_mib": idle_mib,
        "ollama_ps_samples": ps_rows,
    }


def serving_facts() -> dict[str, Any]:
    return {
        "ollama_version": _out("ollama", "--version").removeprefix("ollama version is ").strip(),
        "gpu": _out("nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"),
        "ollama_server_env": {name: os.environ.get(name) for name in OLLAMA_SERVER_VARS},
        "llm_base_url_set": bool(os.environ.get("LLM_BASE_URL")),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tags", nargs="+", required=True, help="Ollama 모델 태그(실행 순서)")
    parser.add_argument("--runs", type=int, default=2, help="태그당 실행 회수")
    parser.add_argument("--out", type=Path, required=True, help="결과 폴더(채점 제출물과 분리)")
    args = parser.parse_args(argv)
    if not os.environ.get("LLM_BASE_URL"):
        parser.error("LLM_BASE_URL 환경변수가 필요합니다")
    facts = serving_facts()
    for tag in args.tags:
        folder = args.out / slug(tag)
        folder.mkdir(parents=True, exist_ok=True)
        listed = [line.split() for line in _out("ollama", "list").splitlines()[1:]]
        tag_id = next((row[1] for row in listed if row and row[0] == tag), None)
        if not tag_id:
            print(f"skip {tag}: ollama list에 없음", file=sys.stderr)
            continue
        facts = {**facts, "tag_id": tag_id}
        for number in range(1, args.runs + 1):
            report = folder / f"run-{number}.json"
            if report.exists():
                print(f"skip {report}: 이미 있음", file=sys.stderr)
                continue
            _unload_all()
            time.sleep(3)
            record = {"started_at": _now(), **facts, **run_once(tag, report, _gpu_used_mib())}
            record["finished_at"] = _now()
            report.with_suffix(".serving.json").write_text(
                json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(f"{tag} run {number}: exit {record['exit_code']}, {record['wall_s']}s", flush=True)
    _unload_all()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
