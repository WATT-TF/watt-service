"""docs/phases/P*.md task 표 검사 (표준 라이브러리만 사용).

검사: ID 형식·파일 단계 일치·중복, 필수 칸, 선행 ID 존재, 상태 값.

  python infra/checks/check_phases.py

종료 코드: 0 통과, 1 위반
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASES = ROOT / "docs" / "phases"
ID_RE = re.compile(r"^P(\d)-[XDABFI]\d{2}$")
STATUSES = {"대기", "완료", "보류"}
COLUMNS = 7  # ID | 담당 | 할 일 | 선행 | 완료 조건 | 기한 | 상태


@dataclass(frozen=True)
class Task:
    id: str
    owner: str
    deps: tuple[str, ...]
    status: str
    file: str
    line: int


def split_row(line: str) -> list[str]:
    # 셀 안의 링크·코드에 `|`가 없다는 전제(표 형식 규칙)
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def parse(path: Path) -> tuple[list[Task], list[str]]:
    tasks: list[Task] = []
    problems: list[str] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not re.match(r"^\|\s*P\d-", line):
            continue
        where = f"{path.relative_to(ROOT).as_posix()}:{number}"
        cells = split_row(line)
        if len(cells) != COLUMNS:
            problems.append(f"{where}: 칸 수 {len(cells)} (필요 {COLUMNS})")
            continue
        task_id, owner, work, deps, done, due, status = cells
        match = ID_RE.match(task_id)
        if not match:
            problems.append(f"{where}: ID 형식 오류 '{task_id}' (예: P1-D02)")
            continue
        if f"P{match.group(1)}" != path.stem:
            problems.append(f"{where}: {task_id} 가 {path.name} 에 있음(단계 불일치)")
        for name, value in (("담당", owner), ("할 일", work), ("완료 조건", done), ("기한", due)):
            if not value:
                problems.append(f"{where}: {task_id} {name} 비어 있음")
        if status not in STATUSES:
            problems.append(f"{where}: {task_id} 상태 '{status}' (허용: {', '.join(sorted(STATUSES))})")
        dep_ids = () if deps in {"-", ""} else tuple(d.strip() for d in deps.split(","))
        tasks.append(Task(task_id, owner, dep_ids, status, path.name, number))
    return tasks, problems


def main() -> int:
    files = sorted(PHASES.glob("P[0-9].md"))
    tasks: list[Task] = []
    problems: list[str] = []
    for path in files:
        found, issues = parse(path)
        tasks.extend(found)
        problems.extend(issues)
    seen: dict[str, Task] = {}
    for task in tasks:
        if task.id in seen:
            problems.append(
                f"{task.file}:{task.line}: ID 중복 {task.id} (처음: {seen[task.id].file}:{seen[task.id].line})"
            )
        seen.setdefault(task.id, task)
    for task in tasks:
        for dep in task.deps:
            if dep not in seen:
                problems.append(f"{task.file}:{task.line}: {task.id} 선행 '{dep}' 없음")
            elif task.status == "완료" and seen[dep].status != "완료":
                problems.append(f"{task.file}:{task.line}: {task.id} 완료인데 선행 {dep} 가 '{seen[dep].status}'")
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print(f"\nphase 문서 검사 실패: {len(problems)}건. 규칙: docs/phases/README.md", file=sys.stderr)
        return 1
    print(f"PHASES_OK ({len(tasks)} tasks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
