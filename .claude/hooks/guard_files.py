"""PreToolUse(Edit|Write|MultiEdit|NotebookEdit): 손으로 고치면 안 되는 파일을 막는다.

막는 대상
  - 제공 데이터: data/provided/* (README.md·SHA256SUMS 제외), 00~04_*.csv, 05_questions*.jsonl
  - 비밀정보: .env, .env.* (.env.example 제외)
  - 자동 생성물: uv.lock, fe/package-lock.json, contracts/api/openapi.json, data/evidence/results/** (생성 스크립트로만 갱신)

exit 2 → 도구 호출을 막고 stderr 를 Claude 에게 보여 준다.
"""

import json
import os
import re
import sys
from pathlib import Path

RULES = [
    (re.compile(r"^data/provided/(?!README\.md$|SHA256SUMS$)"), "제공 데이터 폴더는 읽기 전용이다"),
    (re.compile(r"(^|/)0[0-4]_[^/]*\.csv$"), "제공 CSV(00~04)는 수정하지 않는다"),
    (re.compile(r"(^|/)05_questions[^/]*\.jsonl$"), "공개 질문 파일은 수정하지 않는다"),
    (re.compile(r"(^|/)\.env(\.(?!example$)[^/]*)?$"), ".env 는 직접 다루지 않는다 (.env.example 만 수정)"),
    (re.compile(r"^uv\.lock$"), "uv.lock 은 `uv lock` 으로만 갱신한다"),
    (re.compile(r"^fe/package-lock\.json$"), "package-lock.json 은 npm 으로만 갱신한다"),
    (
        re.compile(r"^contracts/api/openapi\.json$"),
        "openapi.json 은 `make openapi`(watt_be.export_openapi)로만 갱신한다",
    ),
    (re.compile(r"^data/evidence/results/"), "근거 결과물은 생성 스크립트(watt_data.evidence.build)로만 갱신한다"),
]


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    tool_input = payload.get("tool_input") or {}
    raw = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not raw:
        return 0
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or ".").resolve()
    path = Path(raw)
    path = path if path.is_absolute() else root / path
    try:
        relative = path.resolve().relative_to(root).as_posix()
    except ValueError:
        return 0
    for pattern, reason in RULES:
        if pattern.search(relative):
            print(f"차단: {relative} — {reason}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
