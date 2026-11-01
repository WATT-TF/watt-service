"""생성기 출력 → 다른 모델 렌더링: 질문·정답·메타는 그대로, prompt·completion만 프로필 형식으로 바뀐다."""

import json

import pytest

from watt_ai.ext.finetune import rerender
from watt_ai.ext.finetune.dataset import to_record
from watt_ai.ext.finetune.profile import load_profile
from watt_ai.ext.finetune.templates import Call

TOOLS = [{"type": "function", "function": {"name": "get_smp", "parameters": {"type": "object", "properties": {}}}}]
ONE = [Call("get_smp", {"kind": "최대"})]
TWO = [Call("get_smp", {"kind": "최대"}), Call("get_smp", {"kind": "최소"})]


class _Sample:
    def __init__(self, question, calls):
        self.question, self.calls = question, calls
        self.template_id, self.group, self.split, self.holdout, self.alternatives = "t1", "g", "train", ("alias",), ()
        self.tags = ()


def _record(question, calls):
    return to_record(_Sample(question, calls), "시스템", TOOLS, thinking=False)


def _fake_template(messages, *, tools, tokenize, add_generation_prompt, **kwargs):
    assert tokenize is False and add_generation_prompt is True and len(messages) == 2
    return f"[{kwargs}|{len(tools)}]{messages[0]['content']}/{messages[1]['content']}>"


def test_qwen_profile_reproduces_generator_strings():
    record = _record("질문", TWO)
    again = rerender.rerender_record(record, TOOLS, load_profile("qwen3-8b"), None, thinking=False)
    assert again == record


def test_chat_template_profile_changes_only_prompt_and_completion():
    record = _record("질문", ONE)
    out = rerender.rerender_record(record, TOOLS, load_profile("llama31-8b"), _fake_template, thinking=False)
    assert out["prompt"] == "[{'date_string': '26 Jul 2024'}|1]시스템/질문>"
    assert out["completion"] == '{"name": "get_smp", "parameters": {"kind": "최대"}}<|eot_id|>'
    assert {k: v for k, v in out.items() if k not in ("prompt", "completion")} == {
        k: v for k, v in record.items() if k not in ("prompt", "completion")
    }


def test_multi_call_samples_are_skipped_only_when_template_cannot_express_them():
    records = [_record("하나", ONE), _record("둘", TWO)]
    kept, skipped = rerender.rerender_split(records, TOOLS, load_profile("llama31-8b"), _fake_template, thinking=False)
    assert skipped == 1 and [r["messages"][1]["content"] for r in kept] == ["하나"]
    kept, skipped = rerender.rerender_split(
        records, TOOLS, load_profile("granite33-8b"), _fake_template, thinking=False
    )
    assert skipped == 0 and kept[1]["completion"].startswith("<|tool_call|>[")


def test_chat_template_mode_needs_tokenizer():
    with pytest.raises(ValueError, match="토크나이저"):
        rerender.rerender_record(_record("q", ONE), TOOLS, load_profile("llama31-8b"), None, thinking=False)


def test_cli_writes_profile_render_and_keeps_split_and_leakage(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    for split, rows in (("train", [_record("a", ONE), _record("b", TWO)]), ("eval", [_record("c", ONE)])):
        (source / f"{split}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    (source / "tools.json").write_text(json.dumps(TOOLS))
    summary = {
        "render": {"format": "qwen3_chat_template_tools", "thinking": False, "prompt_version": "plan_v0"},
        "split_rule": {"unit": "template_and_alias_holdout"},
        "leakage": {"passed": True},
    }
    (source / "summary.json").write_text(json.dumps(summary))
    out = tmp_path / "out"
    assert rerender.main(["--data", str(source), "--profile", "qwen3-8b", "--out", str(out)]) == 0
    for name in ("train.jsonl", "eval.jsonl", "tools.json"):
        assert (out / name).read_bytes() == (source / name).read_bytes()
    written = json.loads((out / "summary.json").read_text())
    assert written["split_rule"] == summary["split_rule"] and written["leakage"] == {"passed": True}
    assert written["render"]["profile"] == "qwen3-8b"
    assert written["rerendered_from"]["skipped_multi_call"] == {"train": 0, "eval": 0}

    summary["leakage"] = {"passed": False}
    (source / "summary.json").write_text(json.dumps(summary))
    assert rerender.main(["--data", str(source), "--profile", "qwen3-8b", "--out", str(out)]) == 1
