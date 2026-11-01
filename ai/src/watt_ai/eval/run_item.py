"""Run one question the way the evaluator does and record everything it left behind.

The evaluator runs ``run_batch.py`` per question and reads the output file, so the
item keeps process facts (exit code, timeout, measured time) separate from answer
file facts (exists, raw text, JSON parse, schema).  A failed answer is preserved in
``answer_file`` instead of being dropped; the top-level fields stay the scorable
answer only, so the semantic digest of normal answers does not change.
"""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[4]  # 저장소 루트(run_batch.py 위치)
# 명세 07: 문항당 제한시간. 초과하면 그때까지 쓴 결과 파일도 채점하지 않고, 응답시간에는 제한시간을 넣는다
TIME_LIMIT_S = 120
ERROR_KEYS = ("not_implemented", "invalid_input", "timeout", "other_error")
TERMINAL_STATUSES = ("answered", "partial", "refused")

Command = Callable[[Path, Path], list[str]]


def batch_command(input_path: Path, output_dir: Path) -> list[str]:
    return [sys.executable, str(ROOT / "run_batch.py"), "--input", str(input_path), "--output", str(output_dir)]


def error_item(
    record: dict[str, Any], plan: dict[str, Any], code: str, message: str, latency: int = 0
) -> dict[str, Any]:
    """Return a complete terminal item even when one child run fails."""
    if code not in ERROR_KEYS:
        code = "other_error"
    return {
        "query_id": record.get("query_id"),
        "question": record.get("question", ""),
        "classification": plan.get("status"),
        "outcome": "error",
        "status": None,
        "terminal_status": code,
        "plan": plan,
        "output_path": None,
        "error_code": code,
        "error_message": message,
        "schema_valid": False,
        "figures": [],
        "evidence": [],
        "data_caveats": [],
        "latency_ms": latency,
        "process": None,
        "answer_file": None,
        "recorded_model": None,
    }


def _reject_constant(name: str) -> Any:
    raise ValueError(f"non-standard JSON constant: {name}")


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"number out of range: {text}")
    return value


def parse_answer_json(text: str) -> Any:
    """Standard JSON only: NaN·Infinity and numbers that overflow to infinity raise ValueError."""
    return json.loads(text, parse_constant=_reject_constant, parse_float=_finite_float)


def inspect_answer_file(path: Path, schema: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    """Read the output file as the evaluator would, keeping each check separate.

    NaN·Infinity and numbers that overflow to infinity are parse failures: standard
    JSON has no such values and the report cannot serialise them.  The raw text stays.
    """
    facts: dict[str, Any] = {
        "exists": path.is_file(),
        "sha256": None,
        "raw": None,
        "parsed": False,
        "parse_error": None,
        "schema_valid": None,
        "schema_errors": [],
    }
    if not facts["exists"]:
        return None, facts
    try:
        data = path.read_bytes()
    except OSError as exc:
        facts["parse_error"] = f"cannot read: {exc}"
        return None, facts
    facts["sha256"] = hashlib.sha256(data).hexdigest()
    try:
        facts["raw"] = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        facts["raw"] = data.decode("utf-8", errors="replace")
        facts["parse_error"] = f"not UTF-8: {exc}"
        return None, facts
    try:
        answer = parse_answer_json(facts["raw"])
    except ValueError as exc:
        facts["parse_error"] = str(exc)
        return None, facts
    facts["parsed"] = True
    errors = list(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(answer))
    facts["schema_valid"] = not errors
    facts["schema_errors"] = [error.message for error in errors[:3]]
    return answer, facts


def recorded_model(answer: Any) -> str | None:
    """``meta.model`` as written in the answer; None when the answer does not record one."""
    meta = answer.get("meta") if isinstance(answer, dict) else None
    model = meta.get("model") if isinstance(meta, dict) else None
    return model if isinstance(model, str) else None


def _stderr_error(stderr: str) -> tuple[str, str]:
    try:
        error = json.loads((stderr or "{}").splitlines()[-1])
    except (ValueError, IndexError):
        error = {"error_code": "other_error", "message": stderr.strip() or "batch failed"}
    if not isinstance(error, dict):
        error = {"error_code": "other_error", "message": stderr.strip() or "batch failed"}
    return str(error.get("error_code", "other_error")), str(error.get("message", "batch failed"))


def run_child(
    record: dict[str, Any],
    work: Path,
    schema: dict[str, Any],
    plan: dict[str, Any],
    command: Command | None = None,
    time_limit_s: float = TIME_LIMIT_S,
) -> dict[str, Any]:
    """Run one child process and classify its outcome.

    ``elapsed_ms`` is measured from just before the child starts until it exits or
    times out; parent-side planning, input writing and answer checks are outside it.
    ``latency_ms`` is the evaluation time: the time limit on timeout, else elapsed.
    """
    query_id = record.get("query_id")
    input_path = work / f"{query_id}.jsonl"
    output_dir = work / "outputs" / str(query_id)
    try:
        input_path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    except Exception as exc:
        return error_item(record, plan, "other_error", f"cannot create item input: {exc}")
    argv = (command or batch_command)(input_path, output_dir)
    exit_code: int | None = None
    timed_out = False
    failure: tuple[str, str] | None = None
    stderr = ""
    started = time.perf_counter()
    try:
        # stderr가 UTF-8이 아니어도 종료 코드를 잃지 않도록 깨진 바이트는 바꿔 읽는다
        proc = subprocess.run(
            argv, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=time_limit_s
        )
        exit_code, stderr = proc.returncode, proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        timed_out, failure = True, ("timeout", str(exc))
    except Exception as exc:
        failure = ("other_error", str(exc))
    elapsed = int((time.perf_counter() - started) * 1000)
    latency = int(time_limit_s * 1000) if timed_out else elapsed

    # 종료 코드·시간 초과와 상관없이 파일을 확인한다(시간 초과 파일은 진단용으로만 남긴다).
    answer_path = output_dir / f"{query_id}.json"
    answer, facts = inspect_answer_file(answer_path, schema)
    observed = {
        "process": {"exit_code": exit_code, "timed_out": timed_out, "elapsed_ms": elapsed},
        "answer_file": facts,
        "recorded_model": recorded_model(answer),
    }
    if failure is None and exit_code == 0 and facts["exists"]:
        if not facts["parsed"]:
            failure = ("other_error", f"invalid answer JSON: {facts['parse_error']}")
        elif not facts["schema_valid"]:
            failure = ("other_error", "answer schema validation failed: " + "; ".join(facts["schema_errors"]))
        elif answer.get("status") not in TERMINAL_STATUSES:
            failure = ("other_error", f"invalid terminal answer status: {answer.get('status')!r}")
    elif failure is None:
        failure = _stderr_error(stderr)
    if failure is not None:
        return {**error_item(record, plan, failure[0], failure[1], latency), **observed}
    return {
        "query_id": query_id,
        "question": record["question"],
        "classification": plan.get("status"),
        "outcome": "answer",
        "status": answer["status"],
        "terminal_status": answer["status"],
        "plan": plan,
        "output_path": str(answer_path.relative_to(work.parent)),
        "error_code": None,
        "error_message": None,
        "schema_valid": True,
        "figures": answer.get("figures", []),
        "evidence": answer.get("evidence", []),
        "data_caveats": answer.get("data_caveats", []),
        "latency_ms": latency,
        **observed,
    }
