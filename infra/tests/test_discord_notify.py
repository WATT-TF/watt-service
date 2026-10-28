"""infra/scripts/discord_notify.py 테스트. 네트워크 없이 가짜 fetch·post 로 본다."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "discord_notify.py"


@pytest.fixture(scope="module")
def notify():
    spec = importlib.util.spec_from_file_location("discord_notify", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["discord_notify"] = module
    spec.loader.exec_module(module)
    return module


def _pr(**overrides) -> dict:
    pr = {
        "number": 7,
        "title": "[P1-I01] chore(infra): 합성 제목",
        "draft": False,
        "merged": False,
        "merged_by": None,
        "user": {"login": "author1", "avatar_url": "https://example.invalid/a.png"},
        "head": {"ref": "chore/infra-p1-i01-sample"},
        "base": {"ref": "main"},
        "html_url": "https://example.invalid/pr/7",
    }
    pr.update(overrides)
    return pr


def _fields(embed: dict) -> dict:
    return {f["name"]: f["value"] for f in embed["fields"]}


def _pr_event(action: str, **pr_overrides) -> dict:
    return {"action": action, "pull_request": _pr(**pr_overrides), "sender": {"login": "author1"}}


def _push_event() -> dict:
    return {
        "head_commit": {"id": "abcdef1234567890", "message": "합성 커밋\n\n본문"},
        "commits": [{}, {}],
        "pusher": {"name": "pusher1"},
        "compare": "https://example.invalid/compare",
        "sender": {"login": "pusher1"},
    }


def test_only_merge_is_announced_among_pr_events(notify):
    for action, extra in [("opened", {}), ("opened", {"draft": True}), ("ready_for_review", {}), ("closed", {})]:
        assert notify.message_for("pull_request_target", _pr_event(action, **extra), fetch=None) is None
    embed = notify.message_for("pull_request_target", _pr_event("closed", merged=True), lambda _: [])
    assert "병합" in embed["title"] and "#7" in embed["title"]
    assert embed["url"] == "https://example.invalid/pr/7" and embed["color"] == notify.COLOR_MERGED
    assert embed["author"] == {"name": "author1", "icon_url": "https://example.invalid/a.png"}
    fields = _fields(embed)
    assert fields["Task"] == "`P1-I01`"
    assert fields["Base"] == "`main`" and fields["Compare"] == "`chore/infra-p1-i01-sample`"


def test_merge_lists_only_infra_files(notify):
    files = [{"filename": "docker-compose.yml"}, {"filename": "data/src/x.py"}, {"filename": "infra/db/a.sql"}]
    calls = []

    def fetch(path):
        calls.append(path)
        return files

    embed = notify.message_for(
        "pull_request_target", _pr_event("closed", merged=True, merged_by={"login": "merger1"}), fetch
    )
    assert "병합" in embed["title"] and embed["color"] == notify.COLOR_MERGED
    fields = _fields(embed)
    assert fields["병합한 사람"] == "merger1"
    infra = fields["🛠 인프라 파일 2개"]
    assert "`docker-compose.yml`" in infra and "data/src/x.py" not in infra
    assert calls == ["pulls/7/files?per_page=100&page=1"]


def test_merge_without_infra_files_has_no_infra_line(notify):
    embed = notify.message_for(
        "pull_request_target", _pr_event("closed", merged=True), lambda _: [{"filename": "fe/src/a.ts"}]
    )
    assert not any("인프라 파일" in name for name in _fields(embed))


def test_push_from_merged_pr_is_silent(notify):
    assert notify.message_for("push", _push_event(), lambda _: [{"number": 7}]) is None


def test_direct_push_warns_after_one_retry(notify):
    calls, waits = [], []

    def fetch(path):
        calls.append(path)
        return []

    embed = notify.message_for("push", _push_event(), fetch, sleep=waits.append)
    assert "main 직접 push" in embed["title"] and embed["color"] == notify.COLOR_WARN
    assert embed["url"] == "https://example.invalid/compare" and embed["description"] == "`abcdef1` 합성 커밋"
    assert _fields(embed) == {"푸시한 사람": "pusher1", "커밋 수": "2개"}
    assert calls == ["commits/abcdef1234567890/pulls"] * 2 and waits == [10]


def test_bot_sender_is_silent(notify):
    event = _pr_event("closed", merged=True)
    event["sender"] = {"login": "github-actions[bot]"}
    assert notify.message_for("pull_request_target", event, fetch=None) is None


def test_payload_blocks_mentions_and_adds_repo_footer(notify):
    payload = notify.build_payload({"title": "@everyone"}, "org/repo")
    assert payload["allowed_mentions"] == {"parse": []}
    assert payload["embeds"] == [{"title": "@everyone", "footer": {"text": "org/repo"}}]


def test_long_title_and_file_list_are_clipped(notify):
    files = [{"filename": f"infra/f{i}.sql"} for i in range(12)]
    embed = notify.message_for(
        "pull_request_target", _pr_event("closed", merged=True, title="가" * 400), lambda _: files
    )
    assert len(embed["title"]) == notify.MAX_TITLE and embed["title"].endswith("…")
    infra = _fields(embed)["🛠 인프라 파일 12개"]
    assert "`infra/f9.sql`" in infra and "`infra/f10.sql`" not in infra and infra.endswith("외 2개")


def test_main_without_webhook_skips(notify, monkeypatch):
    monkeypatch.delenv("DISCORD_WEBHOOK_URL", raising=False)
    assert notify.main(fetch=None, post=None) == 0


def test_main_posts_and_survives_send_failure(notify, monkeypatch, tmp_path, capsys):
    event_path = tmp_path / "event.json"
    event_path.write_text(json.dumps(_pr_event("closed", merged=True)), encoding="utf-8")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://example.invalid/hook")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_path))
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request_target")
    sent = []
    assert notify.main(fetch=lambda _: [], post=lambda url, payload: sent.append(payload)) == 0
    assert "병합" in sent[0]["embeds"][0]["title"]

    def broken(url, payload):
        raise OSError("down")

    assert notify.main(fetch=lambda _: [], post=broken) == 0
    assert "::warning::Discord 알림 실패" in capsys.readouterr().out
