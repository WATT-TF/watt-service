"""영역 경계·채점 경로 격리 검사 (표준 라이브러리만 사용).

규칙(의존 방향·채점 경로 격리·접속정보 리터럴·모듈 크기)은 같은 폴더의 architecture.toml 에 있다. 같은 검사를 세 곳에서 쓴다.
  - Claude Code hooks (.claude/hooks/*)      : 파일을 고친 직후, 작업을 마치기 전
  - pre-commit                                : 커밋 전
  - GitHub Actions (.github/workflows/ci.yml) : PR

사용법
  python infra/checks/check_architecture.py               # 저장소 전체
  python infra/checks/check_architecture.py a.py b.py     # 지정 파일만 (hook용)

종료 코드: 0 통과, 1 위반, 2 설정 오류
"""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = Path(__file__).with_name("architecture.toml")

# 영역 폴더 → 파이썬 소스 루트. 새 패키지를 만들면 여기에 한 줄 추가한다.
SOURCE_ROOTS = {
    "watt_contracts": ROOT / "contracts" / "src",
    "watt_data": ROOT / "data" / "src",
    "watt_ai": ROOT / "ai" / "src",
    "watt_be": ROOT / "be" / "src",
}
# 루트의 제출용 진입점도 채점 경로로 본다.
ENTRYPOINTS = {ROOT / "run_batch.py": "run_batch"}


@dataclass(frozen=True)
class Violation:
    path: Path
    line: int
    message: str

    def __str__(self) -> str:
        try:
            shown = self.path.relative_to(ROOT).as_posix()
        except ValueError:
            shown = str(self.path)
        return f"{shown}:{self.line}: {self.message}"


def load_config() -> dict:
    with CONFIG.open("rb") as handle:
        return tomllib.load(handle)


def module_name(path: Path) -> str | None:
    path = path.resolve()
    if path in ENTRYPOINTS:
        return ENTRYPOINTS[path]
    for root in SOURCE_ROOTS.values():
        try:
            relative = path.relative_to(root)
        except ValueError:
            continue
        parts = list(relative.with_suffix("").parts)
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        return ".".join(parts) if parts else None
    return None


def _resolve_relative(current: str, is_package: bool, level: int, target: str | None) -> str:
    base = current.split(".")
    if not is_package:
        base = base[:-1]
    if level > 1:
        base = base[: len(base) - (level - 1)]
    return ".".join([*base, target] if target else base)


def imports_of(path: Path, module: str) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    is_package = path.name == "__init__.py"
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend((node.lineno, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = _resolve_relative(module, is_package, node.level, node.module)
            else:
                base = node.module or ""
            found.append((node.lineno, base))
            # `from watt_ai import ext` 같은 형태도 잡는다
            found.extend((node.lineno, f"{base}.{alias.name}") for alias in node.names if alias.name != "*")
        elif isinstance(node, ast.Call) and getattr(node.func, "id", None) == "__import__":
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                found.append((node.lineno, node.args[0].value))
    return found


def string_constants(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return [
        (node.lineno, node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]


def _matches(name: str, prefixes: list[str]) -> str | None:
    for prefix in prefixes:
        if name == prefix or name.startswith(prefix + "."):
            return prefix
    return None


def check_file(path: Path, config: dict) -> list[Violation]:
    module = module_name(path)
    if module is None:
        return []
    top = module.split(".")[0]
    layers: dict[str, list[str]] = config["layers"]
    grading = config["grading"]
    in_grading = module == "run_batch" or _matches(module, grading["modules"]) is not None

    try:
        imported = imports_of(path, module)
    except SyntaxError as exc:
        return [Violation(path, exc.lineno or 0, f"구문 오류: {exc.msg}")]

    violations: list[Violation] = []
    for line, name in imported:
        target_top = name.split(".")[0]
        # 1) 영역 의존 방향
        if top in layers and target_top in layers and target_top != top and target_top not in layers[top]:
            violations.append(
                Violation(
                    path, line, f"[layer] {top} 는 {target_top} 를 import 할 수 없다 (허용: {layers[top] or '없음'})"
                )
            )
        # 2) 채점 경로 격리
        if in_grading:
            hit = _matches(name, grading["forbidden_imports"])
            if hit:
                violations.append(
                    Violation(
                        path, line, f"[grading] 채점 경로에서 '{hit}' import 금지 (판정기준: 기본 경로 RAG·DB 분리)"
                    )
                )

    # 3) 채점 경로 LLM 접속정보 하드코딩
    if in_grading:
        patterns = [re.compile(p) for p in config["grading_forbidden_literals"]["patterns"]]
        for line, value in string_constants(path):
            if any(p.search(value) for p in patterns):
                violations.append(Violation(path, line, "[grading] 접속 주소·포트 하드코딩 금지 — 환경변수로 읽는다"))

    # 4) 모듈 크기
    size = config.get("module_size", {})
    if size:
        try:
            relative = path.resolve().relative_to(ROOT).as_posix()
        except ValueError:
            relative = str(path)
        limit = size.get("exceptions", {}).get(relative, size.get("max_lines", 0))
        lines = len(path.read_text(encoding="utf-8").splitlines())
        if limit and lines > limit:
            violations.append(
                Violation(
                    path, lines, f"[size] {lines}줄 > 상한 {limit}줄 — 역할별 모듈로 분리한다(CLAUDE.md 코드 구조 원칙)"
                )
            )

    # 중복 제거(같은 줄의 `from x import y`가 두 번 잡히는 경우)
    unique: dict[tuple[int, str], Violation] = {(v.line, v.message): v for v in violations}
    return list(unique.values())


def all_python_files() -> list[Path]:
    files = [p for root in SOURCE_ROOTS.values() if root.is_dir() for p in root.rglob("*.py")]
    files.extend(p for p in ENTRYPOINTS if p.exists())
    return sorted(files)


def main(argv: list[str]) -> int:
    try:
        config = load_config()
    except (OSError, tomllib.TOMLDecodeError) as exc:
        print(f"architecture.toml 을 읽을 수 없음: {exc}", file=sys.stderr)
        return 2
    targets = [Path(a).resolve() for a in argv if a.endswith(".py")] if argv else all_python_files()
    violations = [v for path in targets if path.exists() for v in check_file(path, config)]
    for violation in violations:
        print(violation, file=sys.stderr)
    if violations:
        print(f"\n영역 경계 검사 실패: {len(violations)}건. 규칙: infra/checks/architecture.toml", file=sys.stderr)
        return 1
    if not argv:
        print(f"ARCHITECTURE_OK ({len(targets)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
