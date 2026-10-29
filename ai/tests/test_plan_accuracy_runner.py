"""run JSON 구성과 비교표: 가짜 클라이언트로 합성 평가 세트를 끝까지 돌린다."""

import json

from watt_ai.eval.plan_accuracy.report import compare_markdown
from watt_ai.eval.plan_accuracy.runner import public_items, redact_endpoint, run, synthetic_items
from watt_ai.eval.plan_accuracy.types import Prediction


class EchoGold:
    """정답을 돌려주되 홀수 문항은 도구 호출 없이, 2번 문항은 본문에만 호출을 남기는 가짜 모델."""

    def __init__(self, items):
        self.expected = {i.question: i.expected for i in items}

    def plan(self, system, question, tools):
        index = int(question[1:])
        if index == 2:  # 서버 파서가 못 읽어 본문에 남은 호출
            return Prediction(tuple(self.expected[question]), 0.3, "content")
        calls = self.expected[question] if index % 2 == 0 else ()
        return Prediction(tuple(calls), 0.1 * (index + 1), "tool_calls" if calls else "none")


def _write_eval(tmp_path):
    rows = []
    for i, (name, args, holdout) in enumerate(
        [
            ("get_generation", {"start_date": "2024-03", "end_date": "2024-03"}, ["template"]),
            ("get_smp", {"kind": "최대", "start_date": "2024-03", "end_date": "2024-04"}, ["alias"]),
            ("refuse", {"reason": "period_out_of_range", "requested": "x"}, ["template"]),
        ]
    ):
        call = {"type": "function", "function": {"name": name, "arguments": args}}
        messages = [
            {"role": "system", "content": "s"},
            {"role": "user", "content": f"q{i}"},
            {"role": "assistant", "content": "", "tool_calls": [call]},
        ]
        rows.append(
            {"prompt": "", "completion": "", "messages": messages, "meta": {"template_id": f"t{i}", "holdout": holdout}}
        )
    (tmp_path / "eval.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")


META = {
    "label": "base",
    "model": "qwen3-8b",
    "endpoint": "http://pod:8000/v1",
    "prompt_version": "plan_v0",
    "seed": 7,
    "dataset": {"name": "synthetic_eval", "n": 3},
}


def test_run_json_records_meta_rules_metrics_and_samples(tmp_path, pa_tools, pa_norm):
    _write_eval(tmp_path)
    items = synthetic_items(tmp_path)
    result = run(items, EchoGold(items), pa_tools, pa_norm, meta=META)
    assert result["schema"] == "plan_accuracy_run_v3"
    assert {k: result[k] for k in ("label", "model", "endpoint", "prompt_version", "seed")} == {
        k: META[k] for k in ("label", "model", "endpoint", "prompt_version", "seed")
    }
    assert result["normalization"]["version"] == "norm_v1" and result["normalization"]["rules"]
    assert result["criteria"]["primary"] == "strict"
    assert result["metrics"]["strict"]["overall"]["args_exact"] == round(1 / 3, 4)
    assert result["metrics"]["lenient"]["overall"]["args_exact"] == round(2 / 3, 4)
    assert result["samples"][1]["parse_source"] == "none" and result["samples"][1]["tool_match"]["strict"] is False
    assert result["samples"][2]["args_exact"] == {"strict": False, "lenient": True}
    json.dumps(result, ensure_ascii=False)  # 직렬화 가능


def test_public_items_have_no_expected_calls():
    (item,) = public_items([{"query_id": "synthetic-1", "question": "질문"}], "sys")
    assert item.expected is None and item.system == "sys"


def test_endpoint_redaction_drops_credentials_and_query():
    assert redact_endpoint("https://user:secret@host.example:8443/v1?key=abc") == "https://host.example:8443/v1"


def test_compare_markdown_has_breakdowns_and_consistency_notes(tmp_path, pa_tools, pa_norm):
    _write_eval(tmp_path)
    items = synthetic_items(tmp_path)
    a = run(items, EchoGold(items), pa_tools, pa_norm, meta=META)
    b = run(items, EchoGold(items), pa_tools, pa_norm, meta={**META, "label": "lora", "prompt_version": "plan_v1"})
    markdown = compare_markdown([a, b])
    assert "base<br>synthetic_eval<br>strict" in markdown and "base<br>synthetic_eval<br>lenient" in markdown
    assert "## 도구별 (strict:" in markdown
    for text in (
        "도구 이름 일치율",
        "인자 완전 일치율",
        "스키마 유효율",
        "`get_smp`",
        "`period_out_of_range`",
        "template+alias" if False else "template",
        "p95 응답시간",
        "프롬프트 버전이 다르다",
    ):
        assert text in markdown, text
