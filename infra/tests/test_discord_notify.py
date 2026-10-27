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
        "user": {"login": "author1"},
        "head": {"ref": "chore/infra-p1-i01-sample"},
        "base": {"ref": "main"},
        "html_url": "https://example.invalid/pr/7",
    }
    pr.update(overrides)
    return pr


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


def test_draft_opened_is_silent_and_ready_is_announced(notify):
    assert notify.message_for("pull_request_target", _pr_event("opened", draft=True), fetch=None) is None
    text = notify.message_for("pull_request_target", _pr_event("ready_for_review"), fetch=None)
    assert "리뷰 요청" in text and "#7" in text and "task `P1-I01`" in text
    assert "`chore/infra-p1-i01-sample` → `main`" in text


def test_merge_lists_only_infra_files(notify):
    files = [{"filename": "docker-compose.yml"}, {"filename": "data/src/x.py"}, {"filename": "infra/db/a.sql"}]
    calls = []

    def fetch(path):
        calls.append(path)
        return files

    text = notify.message_for(
        "pull_request_target", _pr_event("closed", merged=True, merged_by={"login": "merger1"}), fetch
    )
    assert "병합" in text and "merger1" in text
    assert "인프라 파일 2개" in text and "`docker-compose.yml`" in text and "data/src/x.py" not in text
    assert calls == ["pulls/7/files?per_page=100&page=1"]


def test_merge_without_infra_files_has_no_infra_line(notify):
    text = notify.message_for(
        "pull_request_target", _pr_event("closed", merged=True), lambda _: [{"filename": "fe/src/a.ts"}]
    )
    assert "인프라 파일" not in text


def test_closed_without_merge(notify):
    text = notify.message_for("pull_request_target", _pr_event("closed"), fetch=None)
    assert "병합 없이 닫힘" in text


def test_push_from_merged_pr_is_silent(notify):
    assert notify.message_for("push", _push_event(), lambda _: [{"number": 7}]) is None


def test_direct_push_warns_after_one_retry(notify):
    calls, waits = [], []

    def fetch(path):
        calls.append(path)
        return []

    text = notify.message_for("push", _push_event(), fetch, sleep=waits.append)
    assert "main 직접 push" in text and "pusher1" in text and "`abcdef1`" in text and "커밋 2개" in text
    assert calls == ["commits/abcdef1234567890/pulls"] * 2 and waits == [10]


def test_bot_sender_is_silent(notify):
    event = _pr_event("ready_for_review")
    event["sender"] = {"login": "github-actions[bot]"}
    assert notify.message_for("pull_request_target", event, fetch=None) is None


def test_payload_blocks_mentions_and_truncates(notify):
    payload = notify.build_payload("@everyone " + "가" * 3000)
    assert payload["allowed_mentions"] == {"parse": []}
    assert len(payload["content"]) == notify.MAX_CONTENT


def test_main_without_webhook_skips(notify, monkeypatch):
    monkeypatch.delenv("DISCORD_WEBHOOK_URL", raising=False)
    assert notify.main(fetch=None, post=None) == 0


def test_main_posts_and_survives_send_failure(notify, monkeypatch, tmp_path, capsys):
    event_path = tmp_path / "event.json"
    event_path.write_text(json.dumps(_pr_event("ready_for_review")), encoding="utf-8")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://example.invalid/hook")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_path))
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request_target")
    sent = []
    assert notify.main(fetch=None, post=lambda url, payload: sent.append(payload)) == 0
    assert "리뷰 요청" in sent[0]["content"]

    def broken(url, payload):
        raise OSError("down")

    assert notify.main(fetch=None, post=broken) == 0
    assert "::warning::Discord 알림 실패" in capsys.readouterr().out
