"""GitHub Actions(notify 워크플로): PR·main 변경을 Discord 웹훅으로 알린다.

알림 대상
  PR 열림(draft 제외)·리뷰 요청(ready_for_review)·병합(인프라 파일 변경 표시)·병합 없이 닫힘
  main 직접 push(연결된 PR이 없는 커밋) 경고. 병합으로 생긴 push는 PR 알림과 겹치므로 알리지 않는다
입력은 Actions 환경변수(GITHUB_EVENT_NAME·GITHUB_EVENT_PATH·GITHUB_REPOSITORY·GITHUB_API_URL·GITHUB_TOKEN)와
저장소 시크릿 DISCORD_WEBHOOK_URL. 웹훅이 없거나 보내기에 실패해도 종료코드 0(알림 때문에 CI가 빨갛게 되지 않게).
PR 제목 등은 이벤트 JSON 파일에서 읽어 셸을 거치지 않는다. 멘션(@everyone 등)은 allowed_mentions로 막는다.
표준 라이브러리만 쓴다.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable

# 다른 사람이 바꾸면 인프라 담당이 알아야 하는 경로(앞부분 일치)
INFRA_PATHS = (
    "infra/",
    "ai/serving/embed/",
    ".github/",
    "docker-compose.yml",
    "Makefile",
    ".env.example",
    "pyproject.toml",
    "uv.lock",
    ".dockerignore",
    ".gitattributes",
    "docs/guides/DB_접속_안내.md",
)
TASK_ID = re.compile(r"\[(P\d-[A-Z]\d{2})\]")
MAX_CONTENT = 1900  # Discord content 한도 2000자
MAX_FILES_SHOWN = 10
REQUEST_ERRORS = (urllib.error.URLError, OSError, ValueError)

Fetch = Callable[[str], object]


def task_id(title: str) -> str | None:
    match = TASK_ID.search(title or "")
    return match.group(1) if match else None


def infra_files(files: list[str]) -> list[str]:
    return [f for f in files if f.startswith(INFRA_PATHS)]


def _is_bot(event: dict) -> bool:
    return (event.get("sender") or {}).get("login", "").endswith("[bot]")


def pr_message(action: str, pr: dict, files: list[str]) -> str | None:
    """PR 이벤트 → 알림 문장. 알리지 않을 이벤트면 None."""
    if action == "opened" and pr.get("draft"):
        return None
    if action == "opened":
        head = "🟢 **PR 열림**"
    elif action == "ready_for_review":
        head = "🟢 **리뷰 요청**"
    elif action == "closed" and pr.get("merged"):
        head = f"✅ **병합** (by {(pr.get('merged_by') or {}).get('login', '?')})"
    elif action == "closed":
        head = "⚪ **병합 없이 닫힘**"
    else:
        return None
    lines = [
        f"{head} #{pr['number']} {pr['title']}",
        f"{pr['user']['login']} · `{pr['head']['ref']}` → `{pr['base']['ref']}`"
        + (f" · task `{task_id(pr['title'])}`" if task_id(pr["title"]) else ""),
    ]
    changed = infra_files(files)
    if action == "closed" and pr.get("merged") and changed:
        shown = ", ".join(f"`{f}`" for f in changed[:MAX_FILES_SHOWN])
        more = f" 외 {len(changed) - MAX_FILES_SHOWN}개" if len(changed) > MAX_FILES_SHOWN else ""
        lines.append(f"🛠 인프라 파일 {len(changed)}개: {shown}{more}")
    lines.append(pr["html_url"])
    return "\n".join(lines)


def push_message(event: dict, associated_prs: list) -> str | None:
    """main push → 직접 push 경고. 연결된 PR이 있으면(병합으로 생긴 커밋) None."""
    if associated_prs or event.get("deleted") or not event.get("head_commit"):
        return None
    commit = event["head_commit"]
    first_line = (commit.get("message") or "").splitlines()[0] if commit.get("message") else ""
    pusher = (event.get("pusher") or {}).get("name", "?")
    return "\n".join(
        [
            f"⚠️ **main 직접 push** (PR 없음) by {pusher} · 커밋 {len(event.get('commits') or [])}개",
            f"`{commit['id'][:7]}` {first_line}",
            event.get("compare", ""),
        ]
    )


def build_payload(content: str) -> dict:
    if len(content) > MAX_CONTENT:
        content = content[: MAX_CONTENT - 1] + "…"
    return {"content": content, "allowed_mentions": {"parse": []}}


def message_for(event_name: str, event: dict, fetch: Fetch, sleep: Callable[[float], None] = time.sleep) -> str | None:
    """이벤트 → 알림 문장. fetch(경로)는 GitHub API GET(JSON)."""
    if _is_bot(event):
        return None
    if event_name == "pull_request_target":
        pr = event["pull_request"]
        files: list[str] = []
        if event.get("action") == "closed" and pr.get("merged"):
            files = _pr_files(fetch, pr["number"])
        return pr_message(event.get("action", ""), pr, files)
    if event_name == "push":
        sha = (event.get("head_commit") or {}).get("id")
        if not sha:
            return None
        prs = fetch(f"commits/{sha}/pulls")
        if not prs:  # 병합 직후에는 연결이 늦게 잡힐 수 있어 한 번 더 본다
            sleep(10)
            prs = fetch(f"commits/{sha}/pulls")
        return push_message(event, list(prs or []))
    return None


def _pr_files(fetch: Fetch, number: int) -> list[str]:
    names: list[str] = []
    for page in range(1, 31):  # API 한도 3000개
        batch = fetch(f"pulls/{number}/files?per_page=100&page={page}") or []
        names += [f["filename"] for f in batch]
        if len(batch) < 100:
            break
    return names


def _github_fetch(path: str) -> object:
    api = os.environ["GITHUB_API_URL"].rstrip("/")
    req = urllib.request.Request(f"{api}/repos/{os.environ['GITHUB_REPOSITORY']}/{path}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post(webhook: str, payload: dict) -> None:
    req = urllib.request.Request(webhook, data=json.dumps(payload).encode("utf-8"), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", "watt-service-notify")  # 기본 urllib UA는 Discord가 막을 수 있다
    with urllib.request.urlopen(req, timeout=30):
        pass


def main(fetch: Fetch = _github_fetch, post: Callable[[str, dict], None] = _post) -> int:
    webhook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not webhook:
        print("DISCORD_WEBHOOK_URL 없음: 알림 건너뜀")
        return 0
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as f:
        event = json.load(f)
    try:
        content = message_for(os.environ.get("GITHUB_EVENT_NAME", ""), event, fetch)
        if content is None:
            print("알림 대상 아님")
            return 0
        post(webhook, build_payload(content))
    except REQUEST_ERRORS as exc:  # 알림 실패로 CI를 실패시키지 않는다
        print(f"::warning::Discord 알림 실패: {type(exc).__name__}")
        return 0
    print("DISCORD_NOTIFY_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
