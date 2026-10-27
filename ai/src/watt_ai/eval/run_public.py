"""Execute the public question file as runtime input and publish one report."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from watt_contracts import load_schema
from watt_data.paths import provided_files, public_questions_path

from ..core.planner import QueryPlanner
from .leakage import audit_generation_sources

ROOT = Path(__file__).resolve().parents[4]  # 저장소 루트(run_batch.py 위치)
GENERATOR_ID = "watt-grounded-v1"
# 코드 해시 대상: 채점 경로 소스
CODE_ROOTS = (ROOT / "ai" / "src" / "watt_ai" / "core", ROOT / "data" / "src" / "watt_data" / "query")
ERROR_KEYS = ("not_implemented", "invalid_input", "timeout", "other_error")
TERMINAL_STATUSES = ("answered", "partial", "refused")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _schema() -> dict[str, Any]:
    return load_schema()


def _files() -> dict[str, Path]:
    return provided_files()


def _digest_items(items: list[dict[str, Any]]) -> str:
    stable = [
        {key: item.get(key) for key in ("query_id", "status", "figures", "evidence", "data_caveats", "plan")}
        for item in items
    ]
    return hashlib.sha256(_canonical(stable)).hexdigest()


def _publish_no_replace(temp_path: Path, final_path: Path) -> None:
    """Atomically publish a completed report without replacing an existing one.

    Windows rename is atomic within one volume and refuses an existing target.
    This also works in restricted Windows environments where hard-link creation
    is denied.  POSIX rename may replace an existing target, so those platforms
    keep the hard-link publication used by the original no-replace contract.
    """
    if os.name == "nt":
        temp_path.rename(final_path)
        return
    os.link(temp_path, final_path)


def _error_item(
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
    }


def _run_one(record: dict[str, Any], work: Path, schema: dict[str, Any]) -> dict[str, Any]:
    query_id = record.get("query_id")
    input_path = work / f"{query_id}.jsonl"
    output_dir = work / "outputs" / str(query_id)
    started = time.perf_counter()
    try:
        plan = QueryPlanner(_files()["00"]).plan(record.get("question", ""), query_id).to_dict()
    except Exception as exc:
        return _error_item(record, {}, "other_error", f"query plan failed: {exc}")
    try:
        input_path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    except Exception as exc:
        return _error_item(record, plan, "other_error", f"cannot create item input: {exc}")
    try:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "run_batch.py"), "--input", str(input_path), "--output", str(output_dir)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
    except subprocess.TimeoutExpired as exc:
        return _error_item(record, plan, "timeout", str(exc), int((time.perf_counter() - started) * 1000))
    except Exception as exc:
        return _error_item(record, plan, "other_error", str(exc), int((time.perf_counter() - started) * 1000))
    latency = int((time.perf_counter() - started) * 1000)
    answer_path = output_dir / f"{query_id}.json"
    if proc.returncode == 0 and answer_path.exists():
        try:
            answer = json.loads(answer_path.read_text(encoding="utf-8"))
        except Exception as exc:
            return _error_item(record, plan, "other_error", f"invalid answer JSON: {exc}", latency)
        errors = list(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(answer))
        if errors:
            return _error_item(
                record,
                plan,
                "other_error",
                "answer schema validation failed: " + "; ".join(error.message for error in errors[:3]),
                latency,
            )
        status = answer.get("status")
        if status not in TERMINAL_STATUSES:
            return _error_item(record, plan, "other_error", f"invalid terminal answer status: {status!r}", latency)
        return {
            "query_id": query_id,
            "question": record["question"],
            "classification": plan.get("status"),
            "outcome": "answer",
            "status": status,
            "terminal_status": status,
            "plan": plan,
            "output_path": str(answer_path.relative_to(work.parent)),
            "error_code": None,
            "error_message": None,
            "schema_valid": True,
            "figures": answer.get("figures", []),
            "evidence": answer.get("evidence", []),
            "data_caveats": answer.get("data_caveats", []),
            "latency_ms": latency,
        }
    try:
        error = json.loads((proc.stderr or "{}").splitlines()[-1])
    except (ValueError, IndexError):
        error = {"error_code": "other_error", "message": proc.stderr.strip() or "batch failed"}
    code = error.get("error_code", "other_error")
    if code not in ERROR_KEYS:
        code = "other_error"
    return _error_item(record, plan, code, error.get("message", "batch failed"), latency)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", help="공개 질문 JSONL (기본: 제공 데이터 폴더의 05_questions*.jsonl)")
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    input_path = Path(args.input) if args.input else public_questions_path()
    report_path = Path(args.report)
    try:
        records = [json.loads(line) for line in input_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        parser.error(f"invalid public JSONL: {exc}")
    if (
        len(records) != 20
        or any(not isinstance(record, dict) for record in records)
        or len({record.get("query_id") for record in records}) != 20
        or len({record.get("question") for record in records}) != 20
        or any(
            set(record) != {"query_id", "question"}
            or not isinstance(record.get("query_id"), str)
            or not isinstance(record.get("question"), str)
            for record in records
        )
    ):
        parser.error("public input must contain exactly 20 unique query_id/question records")
    started_at = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    with tempfile.TemporaryDirectory(prefix="watt-public-") as temp:
        schema = _schema()
        items = []
        for record in records:
            # Item failures are isolated so every runtime input is attempted.
            try:
                items.append(_run_one(record, Path(temp), schema))
            except Exception as exc:
                items.append(_error_item(record, {}, "other_error", str(exc)))
    counts = {key: 0 for key in ("answered", "partial", "refused", *ERROR_KEYS)}
    for item in items:
        key = item["status"] if item["outcome"] == "answer" else item["error_code"]
        counts[key if key in counts else "other_error"] += 1
    data_hash = hashlib.sha256(b"".join(_sha256(path).encode() for _, path in sorted(_files().items()))).hexdigest()
    code_hash = hashlib.sha256(
        b"".join(_sha256(path).encode() for root in CODE_ROOTS for path in sorted(root.glob("*.py")))
    ).hexdigest()
    report: dict[str, Any] = {
        "generator_id": GENERATOR_ID,
        "report_sha256": None,
        "semantic_digest": _digest_items(items),
        "run_id": str(uuid.uuid4()),
        "started_at": started_at,
        "finished_at": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "completed": (
            len(records) == 20
            and len(items) == 20
            and sum(counts[k] for k in TERMINAL_STATUSES) == 20
            and all(item.get("terminal_status") in TERMINAL_STATUSES for item in items)
            and all(counts[key] == 0 for key in ERROR_KEYS)
        ),
        "input_path": str(input_path),
        "input_sha256": _sha256(input_path),
        "data_sha256": data_hash,
        "code_sha256": code_hash,
        "total": len(records),
        "attempted": len(items),
        "counts": counts,
        "answer_comparison": "unverified_no_gold",
        "items": items,
        "leakage_audit": audit_generation_sources(ROOT, records),
    }
    unsigned = dict(report)
    unsigned.pop("report_sha256", None)
    report["report_sha256"] = hashlib.sha256(_canonical(unsigned)).hexdigest()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{report_path.name}.", suffix=".tmp", dir=report_path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        _publish_no_replace(Path(temp_name), report_path)
    except FileExistsError:
        return 4
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
    return 0 if report["completed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
