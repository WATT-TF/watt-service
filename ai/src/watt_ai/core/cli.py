"""`run_batch.py` 본체: 입출력만 한다. 입력 1줄 JSONL 파싱 → `service.answer` → 답 JSON 쓰기·종료 코드·stderr JSON.

종료 코드: 0 성공, 2 invalid_input, 3 not_implemented, 4 output_conflict, 5 schema_invalid 등(검증 실패),
6 tool_error_exhausted, 7 other_error·unexpected_error, 8 no_calls. 답 생성 규칙은 `service`·`pipeline`에 있다.
`answer`·`AnswerError`는 백엔드(`watt_be.ports.InProcessAgent`)가 이 모듈에서 가져가므로 다시 내보낸다.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from .service import AnswerError, answer, classify

__all__ = ["AnswerError", "answer", "main", "parse_input", "publish_answer"]

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def emit_error(code: str, message: str, query_id: str | None, classification: str | None, exit_code: int) -> int:
    payload = {"error_code": code, "message": message, "query_id": query_id, "classification": classification}
    sys.stderr.buffer.write((json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    sys.stderr.flush()
    return exit_code


def parse_input(path: Path) -> tuple[str, str] | tuple[None, str]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return None, f"cannot read input: {exc}"
    if not raw:
        return None, "input must contain exactly one JSONL record"
    try:
        raw.decode("utf-8")  # UTF-8 유효성만 확인
    except UnicodeDecodeError as exc:
        return None, f"invalid UTF-8: {exc}"
    raw_line = raw[:-1] if raw.endswith(b"\n") else raw
    if raw_line.endswith(b"\r"):
        raw_line = raw_line[:-1]
    if b"\n" in raw_line or not raw_line.strip():
        return None, "input must contain exactly one non-empty JSONL record"
    if len(raw_line) > 16384:
        return None, "input record exceeds 16384 UTF-8 bytes"
    line = raw_line.decode("utf-8")
    try:
        obj = json.loads(line)
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON: {exc}"
    if not isinstance(obj, dict) or set(obj) != {"query_id", "question"}:
        return None, "record must be an object with only query_id and question"
    query_id, question = obj["query_id"], obj["question"]
    if not isinstance(query_id, str) or not isinstance(question, str):
        return None, "query_id and question must be strings"
    if not query_id.strip() or not question.strip():
        return None, "query_id and question must not be blank"
    if not ID_RE.fullmatch(query_id):
        return None, "query_id has an invalid format"
    if not 1 <= len(question) <= 4096:
        return None, "question length must be 1..4096 Unicode code points"
    return query_id, question


def publish_answer(output: Path, answer: dict[str, Any]) -> None:
    output.mkdir(parents=True, exist_ok=True)
    final = output / f"{answer['query_id']}.json"
    fd, temp_name = tempfile.mkstemp(prefix=f".{answer['query_id']}.", suffix=".tmp", dir=output)
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            json.dump(answer, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        # Restricted Windows environments may allow normal writes while
        # denying hard-link creation.  Windows rename is atomic within the
        # same volume and refuses an existing destination, so it preserves
        # the no-replace contract.  POSIX rename may replace a destination;
        # keep hard-link publication there.
        if os.name == "nt":
            temp.rename(final)
        else:
            os.link(temp, final)
    except FileExistsError as exc:
        raise RuntimeError("output_conflict") from exc
    finally:
        try:
            temp.unlink()
        except FileNotFoundError:
            pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    parsed = parse_input(Path(args.input))
    if parsed[0] is None:
        return emit_error("invalid_input", parsed[1], None, "invalid", 2)
    query_id, question = parsed
    try:
        built = answer(query_id, question)
    except AnswerError as exc:
        return emit_error(exc.code, exc.message, query_id, exc.classification, exc.exit_code)
    classification = classify(question, built.get("status"))
    try:
        publish_answer(Path(args.output), built)
    except RuntimeError:
        return emit_error("output_conflict", "output file already exists", query_id, classification, 4)
    except Exception as exc:
        return emit_error("unexpected_error", str(exc), query_id, classification, 7)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
