"""저장소 위생 검사 (표준 라이브러리만 사용): 비밀정보 · 파일 크기 · 제공 데이터 커밋.

검사 대상은 git이 추적하거나 추적할 수 있는 파일(.gitignore 제외)이다.

  python infra/checks/check_repo.py

종료 코드: 0 통과, 1 위반
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

MAX_FILE_BYTES = 10 * 1024 * 1024
# 경로별 예외 상한. 키는 저장소 루트 기준 정확한 경로. 늘릴 때는 docs/decisions 에 기록한다.
PATH_SIZE_LIMITS: dict[str, int] = {
    # 공공 API 대조 근거(설비-일). 원본 수집본이 저장소 밖에 있어 재생성 대신 보관한다 (DEC-20261025-03)
    "data/evidence/results/gen_evidence_daily.jsonl": 30 * 1024 * 1024,
}

# 제공 데이터(00~05·원본)는 커밋하지 않는다 — WATT_DATA_DIR 로 읽는다.
PROVIDED_PATTERNS = [
    re.compile(r"(^|/)0[0-4]_[^/]*\.csv$"),
    re.compile(r"(^|/)05_questions[^/]*\.jsonl$"),
    re.compile(r"(^|/)중부발전_[^/]*원본\.csv$"),
    re.compile(r"^data/provided/(?!README\.md$|SHA256SUMS$)"),
]

TEXT_SUFFIXES = {
    ".css",
    ".csv",
    ".html",
    ".js",
    ".json",
    ".jsonl",
    ".jsx",
    ".ts",
    ".tsx",
    ".lock",
    ".md",
    ".py",
    ".toml",
    ".txt",
    ".yaml",
    ".yml",
    ".sql",
    ".sh",
    ".env",
    ".example",
}
SECRET_PATTERNS = {
    "aws_access_key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "github_token": re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}"),
    "openai_key": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    "anthropic_key": re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}"),
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE" + r" KEY-----"),
    "assigned_secret": re.compile(
        r"(?i)(?:api[_-]?key|access[_-]?token|password|client[_-]?secret)\s*[:=]\s*['\"][^'\"\s]{16,}['\"]"
    ),
}


def repository_files() -> list[str]:
    proc = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    return sorted(raw.decode("utf-8") for raw in proc.stdout.split(b"\0") if raw)


def main() -> int:
    problems: list[str] = []
    for relative in repository_files():
        path = ROOT / relative
        if not path.is_file():
            continue
        name = path.name
        if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
            problems.append(f"{relative}: .env 파일은 커밋하지 않는다")
        if any(p.search(relative) for p in PROVIDED_PATTERNS):
            problems.append(f"{relative}: 제공 데이터는 커밋하지 않는다 (data/provided/README.md 참고)")
        size = path.stat().st_size
        limit = PATH_SIZE_LIMITS.get(relative, MAX_FILE_BYTES)
        if size > limit:
            problems.append(f"{relative}: {size / 1048576:.1f} MiB > 상한 {limit / 1048576:.0f} MiB")
        if path.suffix.casefold() in TEXT_SUFFIXES or name.startswith(".env"):
            if size > limit:
                continue
            try:
                text = path.read_text(encoding="utf-8-sig")
            except UnicodeError:
                continue
            for kind, pattern in SECRET_PATTERNS.items():
                if pattern.search(text):
                    problems.append(f"{relative}: 비밀정보 의심({kind})")
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print(f"\n저장소 위생 검사 실패: {len(problems)}건", file=sys.stderr)
        return 1
    print("REPO_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
