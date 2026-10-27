"""PostToolUse(Edit|Write|MultiEdit): 고친 파이썬 파일을 포맷하고 영역 경계를 검사한다.

- ruff 가 있으면 format 만 적용한다(없으면 건너뜀). lint 자동 수정은 작업 중인 import 를 지울 수 있어 하지 않는다.
- infra/checks/check_architecture.py 로 그 파일의 import 방향·채점 경로 격리를 검사한다.
  위반이면 exit 2 → Claude 가 바로 고치도록 stderr 를 전달한다.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def ruff_command(root: Path) -> list[str] | None:
    for candidate in (root / ".venv" / "bin" / "ruff", root / ".venv" / "Scripts" / "ruff.exe"):
        if candidate.exists():
            return [str(candidate)]
    found = shutil.which("ruff")
    return [found] if found else None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    raw = (payload.get("tool_input") or {}).get("file_path")
    if not raw or not raw.endswith(".py"):
        return 0
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or ".").resolve()
    path = Path(raw) if Path(raw).is_absolute() else root / raw
    if not path.exists():
        return 0

    ruff = ruff_command(root)
    if ruff:
        subprocess.run([*ruff, "format", "--quiet", str(path)], cwd=root, check=False)

    checker = root / "infra" / "checks" / "check_architecture.py"
    if checker.exists():
        result = subprocess.run(
            [sys.executable, str(checker), str(path)], cwd=root, capture_output=True, text=True, check=False
        )
        if result.returncode == 1:
            print(result.stderr.strip(), file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
