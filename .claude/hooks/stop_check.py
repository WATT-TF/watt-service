"""Stop: 작업을 끝내기 전에 영역 경계·저장소 위생을 한 번 더 확인한다 (1초 안쪽).

파이썬이나 설정 파일을 바꾼 경우에만 돈다. 위반이 있으면 exit 2 로 종료를 막고 고치게 한다.
stop_hook_active 가 true 면(이미 한 번 막았으면) 다시 막지 않는다.
"""

import json
import os
import subprocess
import sys
from pathlib import Path


def changed_files(root: Path) -> list[str]:
    tracked = subprocess.run(["git", "diff", "--name-only", "HEAD"], cwd=root, capture_output=True, text=True)
    untracked = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard"], cwd=root, capture_output=True, text=True
    )
    return [line for line in (tracked.stdout + untracked.stdout).splitlines() if line]


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        payload = {}
    if payload.get("stop_hook_active"):
        return 0
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or ".").resolve()
    changed = changed_files(root)
    if not any(name.endswith((".py", ".toml", ".env.example")) or name.startswith("docs/phases/") for name in changed):
        return 0
    failures = []
    for script in ("check_architecture.py", "check_repo.py", "check_phases.py"):
        path = root / "infra" / "checks" / script
        if not path.exists():
            continue
        result = subprocess.run([sys.executable, str(path)], cwd=root, capture_output=True, text=True)
        if result.returncode != 0:
            failures.append(result.stderr.strip())
    if failures:
        print("작업 종료 전 검사 실패 — 고친 뒤 마무리하세요.\n\n" + "\n\n".join(failures), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
