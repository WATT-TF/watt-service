"""`logs/` JSONL(DEC-20261027-03 "`logs/` JSONL 명세"): `<output>/logs/run.jsonl`에 문항당 1줄을 append한다.

`build_record`는 순수 함수, 파일 쓰기는 `append_record`에서만 한다. 부르는 곳은 `cli`뿐이다.
접속정보·`figures` 값·LLM 서술·데이터 파일 경로는 넣지 않는다.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .block_reason import BlockReason

LOG_VERSION = 1


@dataclass(frozen=True)
class RunOutcome:
    """문항 하나의 실행 결과. `answer`는 출력한 답이고, 답 파일을 못 냈으면 None이다."""

    query_id: str
    question: str
    exit_code: int
    latency_ms: int  # 답이 없을 때 쓰는 측정값. 답이 있으면 `meta.latency_ms`
    error_code: str | None = None
    answer: dict[str, Any] | None = None
    trace: dict[str, Any] | None = None
    llm_latency_ms: int | None = None
    block_reason: BlockReason | None = None


def build_record(outcome: RunOutcome, now: datetime) -> dict[str, Any]:
    answer, trace = outcome.answer, outcome.trace or {}
    return {
        "log_version": LOG_VERSION,
        "ts": now.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "query_id": outcome.query_id,
        "question": outcome.question,
        "status": answer["status"] if answer else None,
        "exit_code": outcome.exit_code,
        "error_code": outcome.error_code,
        "block_reason": outcome.block_reason.to_dict() if outcome.block_reason else None,
        "answer_file": f"{outcome.query_id}.json" if answer else None,
        "model": trace.get("model", "none"),
        "prompt_version": trace.get("prompt_version", "none"),
        "plan_source": trace.get("plan_source"),
        "fallback_reason": trace.get("fallback_reason"),
        "plans": trace.get("plans", []),
        "replans": trace.get("replans", 0),
        "replacements": trace.get("replacements", []),
        "follow_ups": trace.get("follow_ups", 0),
        "follow_up_failed": trace.get("follow_up_failed"),
        "narration": trace.get("narration"),
        "validation": answer["validation"] if answer else None,
        "caveats": list(answer["data_caveats"]) if answer else [],
        "latency_ms": answer["meta"]["latency_ms"] if answer else outcome.latency_ms,
        "llm_latency_ms": outcome.llm_latency_ms,
    }


def append_record(output: Path, record: dict[str, Any]) -> None:
    """한 줄을 한 번의 쓰기로 덧붙인다. 같은 `--output`에 여러 프로세스가 쌓아도 줄이 섞이지 않게 한다."""
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
    directory = output / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    fd = os.open(directory / "run.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        os.write(
            fd, line.encode("utf-8", "backslashreplace")
        )  # 짝 없는 서로게이트(LLM 인자)도 JSON 이스케이프로 남긴다
    finally:
        os.close(fd)
