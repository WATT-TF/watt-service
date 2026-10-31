"""GitHub Actions(notify 워크플로): PR·main 변경을 Discord 웹훅으로 알린다.

알림 대상
  PR 열림(draft 제외)·리뷰 요청(draft → ready_for_review)·병합(변경 영역·인프라 파일 표시). 병합 없이 닫힘은 알리지 않는다
  main 직접 push(연결된 PR이 없는 커밋) 경고. 병합으로 생긴 push는 병합 알림과 겹치므로 알리지 않는다
알림은 Discord embed 1개(색 막대·제목 링크·작성자 아바타·필드 표)로 보낸다.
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
# 병합 알림의 "변경 영역": 맨 앞 폴더가 아래 영역이면 그 이름, 나머지(루트 파일·.github 등)는 ROOT_AREA
AREAS = ("contracts", "data", "ai", "be", "fe", "infra", "docs")
ROOT_AREA = "루트 설정"
TASK_ID = re.compile(r"\[(P\d-[A-Z]\d{2})\]")
# Discord embed 한도: 제목 256자, 설명 4096자, 필드 값 1024자
MAX_TITLE = 256
MAX_DESCRIPTION = 4096
MAX_FIELD = 1024
MAX_FILES_SHOWN = 3
# 색은 GitHub 색과 맞춘다(열림 초록, 리뷰 대기 노랑, 병합 보라, 경고 빨강)
COLOR_OPENED = 0x1F883D
COLOR_REVIEW = 0xBF8700
COLOR_MERGED = 0x8250DF
COLOR_WARN = 0xCF222E
# 알리는 PR 동작(병합 제외) → 제목 머리·색
PR_KINDS = {
    "opened": ("🟢 PR 열림", COLOR_OPENED),
    "ready_for_review": ("👀 리뷰 요청", COLOR_REVIEW),
}
REQUEST_ERRORS = (urllib.error.URLError, OSError, ValueError)

Fetch = Callable[[str], object]


def task_id(title: str) -> str | None:
    match = TASK_ID.search(title or "")
    return match.group(1) if match else None


def infra_files(files: list[str]) -> list[str]:
    return [f for f in files if f.startswith(INFRA_PATHS)]


def changed_areas(files: list[str]) -> list[str]:
    tops = {f.split("/", 1)[0] if "/" in f else "" for f in files}
    areas = [a for a in AREAS if a in tops]
    if tops - set(AREAS):
        areas.append(ROOT_AREA)
    return areas


def _is_bot(event: dict) -> bool:
    return (event.get("sender") or {}).get("login", "").endswith("[bot]")


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _field(name: str, value: str, inline: bool = True) -> dict:
    return {"name": name, "value": _clip(value, MAX_FIELD), "inline": inline}


def _author(user: dict | None) -> dict:
    user = user or {}
    author = {"name": user.get("login") or user.get("name") or "?"}
    if user.get("avatar_url"):
        author["icon_url"] = user["avatar_url"]
    if user.get("html_url"):
        author["url"] = user["html_url"]
    return author


def _areas_field(files: list[str]) -> dict:
    return _field("변경 영역", " · ".join([*changed_areas(files), f"파일 {len(files)}개"]), inline=False)


def _infra_field(files: list[str]) -> dict:
    shown = ", ".join(f"`{f}`" for f in files[:MAX_FILES_SHOWN])
    more = f" 외 {len(files) - MAX_FILES_SHOWN}개" if len(files) > MAX_FILES_SHOWN else ""
    return _field(f"🛠 인프라 파일 {len(files)}개", shown + more, inline=False)


def _branch_fields(pr: dict) -> list[dict]:
    fields = [_field("Base", f"`{pr['base']['ref']}`"), _field("Compare", f"`{pr['head']['ref']}`")]
    if task_id(pr["title"]):
        fields.append(_field("Task", f"`{task_id(pr['title'])}`"))
    return fields


def _reviewers(requested: dict) -> str:
    names = [u["login"] for u in requested.get("users") or []]
    names += [f"{t.get('slug') or t.get('name')}(팀)" for t in requested.get("teams") or []]
    return ", ".join(names) or "없음"


def pr_message(action: str, pr: dict, files: list[str], requested: dict | None = None) -> dict | None:
    """PR 이벤트 → 알림 embed. 열림(draft 제외)·리뷰 요청·병합만 알리고 나머지는 None.

    requested는 지정된 리뷰어({"users": [...], "teams": [...]}). 없으면 이벤트의 PR 값을 쓴다.
    """
    if action == "closed" and pr.get("merged"):
        return _merged_message(pr, files)
    if action not in PR_KINDS or pr.get("draft"):
        return None
    head, color = PR_KINDS[action]
    if requested is None:
        requested = {"users": pr.get("requested_reviewers"), "teams": pr.get("requested_teams")}
    fields = _branch_fields(pr) + [_field("리뷰어", _reviewers(requested))]
    if pr.get("changed_files") is not None:
        size = f"파일 {pr['changed_files']}개 · +{pr.get('additions', 0)} −{pr.get('deletions', 0)}"
        fields.append(_field("변경", size))
    embed = {
        "author": _author(pr.get("user")),
        "title": _clip(f"{head} · #{pr['number']} {pr['title']}", MAX_TITLE),
        "url": pr["html_url"],
        "color": color,
        "fields": fields,
    }
    if pr.get("updated_at"):
        embed["timestamp"] = pr["updated_at"]
    return embed


def _merged_message(pr: dict, files: list[str]) -> dict:
    fields = _branch_fields(pr) + [_field("병합한 사람", (pr.get("merged_by") or {}).get("login", "?"))]
    if files:
        fields.append(_areas_field(files))
    if infra_files(files):
        fields.append(_infra_field(infra_files(files)))
    embed = {
        "author": _author(pr.get("user")),
        "title": _clip(f"✅ 병합 · #{pr['number']} {pr['title']}", MAX_TITLE),
        "url": pr["html_url"],
        "color": COLOR_MERGED,
        "fields": fields,
    }
    if pr.get("merged_at"):
        embed["timestamp"] = pr["merged_at"]
    return embed


def push_message(event: dict, associated_prs: list) -> dict | None:
    """main push → 직접 push 경고 embed. 연결된 PR이 있으면(병합으로 생긴 커밋) None."""
    if associated_prs or event.get("deleted") or not event.get("head_commit"):
        return None
    commit = event["head_commit"]
    first_line = (commit.get("message") or "").splitlines()[0] if commit.get("message") else ""
    pusher = (event.get("pusher") or {}).get("name", "?")
    embed = {
        "author": _author(event.get("sender") or {"login": pusher}),
        "title": "⚠️ main 직접 push (PR 없음)",
        "description": _clip(f"`{commit['id'][:7]}` {first_line}", MAX_DESCRIPTION),
        "color": COLOR_WARN,
        "fields": [_field("푸시한 사람", pusher), _field("커밋 수", f"{len(event.get('commits') or [])}개")],
    }
    if event.get("compare"):
        embed["url"] = event["compare"]
    if commit.get("timestamp"):
        embed["timestamp"] = commit["timestamp"]
    return embed


def build_payload(embed: dict, repository: str = "") -> dict:
    if repository:
        embed = {**embed, "footer": {"text": repository}}
    return {"embeds": [embed], "allowed_mentions": {"parse": []}}


def message_for(event_name: str, event: dict, fetch: Fetch, sleep: Callable[[float], None] = time.sleep) -> dict | None:
    """이벤트 → 알림 embed. fetch(경로)는 GitHub API GET(JSON)."""
    if _is_bot(event):
        return None
    if event_name == "pull_request_target":
        pr, action = event["pull_request"], event.get("action", "")
        files: list[str] = []
        requested = None
        if action == "closed" and pr.get("merged"):
            files = _pr_files(fetch, pr["number"])
        elif action in PR_KINDS and not pr.get("draft"):
            requested = _requested_reviewers(fetch, pr["number"])
        return pr_message(action, pr, files, requested)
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


def _requested_reviewers(fetch: Fetch, number: int) -> dict | None:
    """CODEOWNERS 리뷰어는 PR이 열린 직후에 붙어 이벤트 값에 빠질 수 있어 API로 다시 읽는다. 실패하면 None."""
    try:
        return fetch(f"pulls/{number}/requested_reviewers") or None
    except REQUEST_ERRORS:
        return None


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
        embed = message_for(os.environ.get("GITHUB_EVENT_NAME", ""), event, fetch)
        if embed is None:
            print("알림 대상 아님")
            return 0
        post(webhook, build_payload(embed, os.environ.get("GITHUB_REPOSITORY", "")))
    except REQUEST_ERRORS as exc:  # 알림 실패로 CI를 실패시키지 않는다
        print(f"::warning::Discord 알림 실패: {type(exc).__name__}")
        return 0
    print("DISCORD_NOTIFY_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
