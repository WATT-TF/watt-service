"""CLI 끝단: 가짜 OpenAI 호환 서버로 `run` → `rescore` → `compare`·`examples`를 끝까지 돌린다(제공 데이터 없이, CI에서도 실행).

결과 JSON·metrics 구조를 바꾸면 이 테스트가 CLI 출력·비교표까지 함께 확인한다.
"""

import hashlib
import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from watt_ai.eval.plan_accuracy.__main__ import main
from watt_ai.ext.finetune.vocab import build_vocabulary
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo

GEN = {"name": "get_generation", "arguments": {"start_date": "2024-03", "end_date": "2024-03"}}
GEN_APR = {"name": "get_generation", "arguments": {"start_date": "2024-04", "end_date": "2024-04"}}
REFUSE = {"name": "refuse", "arguments": {"reason": "period_out_of_range", "requested": "x"}}


class _Server(BaseHTTPRequestHandler):
    """q0: tool_calls로 정답, q1: 본문 <tool_call>로만 정답(서버 파서 실패), q2: 호출 없음."""

    received: list = []

    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Server.received.append(body)
        question = body["messages"][1]["content"]
        message = {"role": "assistant", "content": ""}
        if question == "q0":
            message["tool_calls"] = [{"function": {"name": GEN["name"], "arguments": json.dumps(GEN["arguments"])}}]
        elif question == "q1":
            message["content"] = "<tool_call>\n" + json.dumps(REFUSE, ensure_ascii=False) + "\n</tool_call>"
        data = json.dumps({"choices": [{"message": message}]}, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture()
def endpoint():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    _Server.received.clear()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/v1"
    httpd.shutdown()


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    """생성기 출력과 같은 모양의 폴더 + 합성 설비표(load_vocabulary 대체)."""
    tools = registry.declarations()
    hq = next(t for t in tools if t["function"]["name"] == "list_facilities")["function"]["parameters"]["properties"][
        "headquarters"
    ]["enum"][0]
    infos = [FacilityInfo("AA-X01", "가람태양광#1", "가람 #1 태양광", hq, "지상형")]
    vocab = build_vocabulary(infos, {"AA-X01": (date(2023, 11, 1), date(2026, 8, 31))}, tools)
    monkeypatch.setattr("watt_ai.ext.finetune.vocab.load_vocabulary", lambda: vocab)

    _write_eval(tmp_path, [GEN, REFUSE, GEN])
    (tmp_path / "tools.json").write_text(json.dumps(tools, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def _write_eval(data_dir, labels, also_accept=None) -> None:
    rows = []
    for i, expected in enumerate(labels):
        messages = [
            {"role": "system", "content": "s"},
            {"role": "user", "content": f"q{i}"},
            {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": expected}]},
        ]
        meta = {"holdout": ["template"], "also_accept": (also_accept or {}).get(i, [])}
        rows.append({"messages": messages, "meta": meta})
    (data_dir / "eval.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")


def _summary(data_dir, thinking: bool) -> None:
    summary = {"render": {"thinking": thinking, "prompt_version": "plan_v0"}, "config": {"seed": 7}}
    (data_dir / "summary.json").write_text(json.dumps(summary), encoding="utf-8")


@pytest.mark.parametrize("thinking", [False, True])
def test_run_then_compare_end_to_end(endpoint, data_dir, monkeypatch, capsys, thinking):
    _summary(data_dir, thinking)
    monkeypatch.setenv("EXT_LLM_BASE_URL", endpoint)
    monkeypatch.setenv("EXT_LLM_MODEL", "fake")
    monkeypatch.delenv("EXT_LLM_EXTRA_BODY", raising=False)
    runs = []
    for label in ("base", "lora"):
        out = data_dir / f"{label}.json"
        assert main(["run", "--data", str(data_dir), "--label", label, "--out", str(out)]) == 0
        runs.append(out)

    printed = json.loads(capsys.readouterr().out.strip().splitlines()[-1])  # run 요약 출력
    assert set(printed) >= {"label", "chat_template_kwargs", "strict", "lenient"}

    result = json.loads(runs[0].read_text(encoding="utf-8"))
    assert result["schema"] == "plan_accuracy_run_v4" and result["criteria"]["primary"] == "strict"
    assert result["thinking"] is thinking and result["chat_template_kwargs"] == {"enable_thinking": thinking}
    assert result["profile"] == "qwen3-8b"  # summary에 프로필이 없으면(이전 생성기 출력) Qwen3 본 경로
    assert all(body["chat_template_kwargs"] == {"enable_thinking": thinking} for body in _Server.received)
    assert result["metrics"]["strict"]["overall"]["args_exact"] == round(1 / 3, 4)
    assert result["metrics"]["lenient"]["overall"]["args_exact"] == round(2 / 3, 4)
    assert result["samples"][1]["parse_source"] == "content"
    sha = lambda name: hashlib.sha256((data_dir / name).read_bytes()).hexdigest()
    assert result["dataset"]["sha256"] == sha("eval.jsonl") and result["dataset"]["tools_sha256"] == sha("tools.json")

    compare_md = data_dir / "compare.md"
    assert main(["compare", *map(str, runs), "--out", str(compare_md)]) == 0
    markdown = compare_md.read_text(encoding="utf-8")
    version = f"{sha('eval.jsonl')[:8]}·{sha('tools.json')[:8]}"
    for text in (
        "base<br>synthetic_eval<br>strict",
        "lora<br>synthetic_eval<br>lenient",
        "## 도구별 (strict:",
        "33.3%",
        "66.7%",
        f"| eval 버전(문항·도구 sha256 앞 8자) | {version} |",
    ):
        assert text in markdown, text
    assert "eval 버전이 run마다 다르다" not in markdown

    # 도구 목록이 다른 eval(같은 문항)로 돈 run을 섞으면 직접 비교하지 말라고 표시한다
    other = json.loads(runs[1].read_text(encoding="utf-8"))
    other["dataset"]["tools_sha256"] = "0" * 64
    runs[1].write_text(json.dumps(other, ensure_ascii=False), encoding="utf-8")
    assert main(["compare", *map(str, runs), "--out", str(compare_md)]) == 0
    assert "synthetic_eval eval 버전이 run마다 다르다" in compare_md.read_text(encoding="utf-8")


def test_run_with_other_model_profile(endpoint, data_dir, monkeypatch):
    """모델 중립 평가 세트를 다른 모델 프로필로: 요청 kwargs·본문 파서가 프로필을 따르고 run JSON에 남는다."""
    _summary(data_dir, False)
    monkeypatch.setenv("EXT_LLM_BASE_URL", endpoint)
    monkeypatch.setenv("EXT_LLM_MODEL", "fake")
    monkeypatch.delenv("EXT_LLM_EXTRA_BODY", raising=False)
    out = data_dir / "llama.json"
    assert main(["run", "--data", str(data_dir), "--label", "llama", "--profile", "llama31-8b", "--out", str(out)]) == 0
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["profile"] == "llama31-8b" and result["chat_template_kwargs"] == {"date_string": "26 Jul 2024"}
    assert all(body["chat_template_kwargs"] == {"date_string": "26 Jul 2024"} for body in _Server.received)
    assert result["samples"][1]["parse_source"] == "none"  # hermes 본문은 llama3_json 형식이 아니다


def test_rescore_relabel_and_examples_without_calling_the_model(endpoint, data_dir, monkeypatch, capsys):
    _summary(data_dir, False)
    monkeypatch.setenv("EXT_LLM_BASE_URL", endpoint)
    monkeypatch.setenv("EXT_LLM_MODEL", "fake")
    monkeypatch.delenv("EXT_LLM_EXTRA_BODY", raising=False)
    original = data_dir / "base.json"
    assert main(["run", "--data", str(data_dir), "--label", "base", "--out", str(original)]) == 0
    requests = len(_Server.received)
    load = lambda path: json.loads(path.read_text(encoding="utf-8"))

    same = data_dir / "same.json"  # 정답·규칙이 그대로면 지표도 그대로
    assert main(["rescore", str(original), "--data", str(data_dir), "--out", str(same)]) == 0
    assert load(same)["metrics"] == load(original)["metrics"]
    assert load(same)["rescored"]["relabeled"] is False and load(same)["label"] == "base"

    _write_eval(data_dir, [GEN_APR, REFUSE, GEN])  # q0 정답이 바뀌면 예측(GEN)은 오답
    changed = data_dir / "changed.json"
    assert main(["rescore", str(original), "--data", str(data_dir), "--relabel", "--out", str(changed)]) == 0
    assert load(changed)["metrics"]["strict"]["overall"]["args_exact"] == 0.0

    _write_eval(data_dir, [GEN_APR, REFUSE, GEN], also_accept={0: [[GEN]]})  # 함께 인정하면 다시 정답
    accepted = data_dir / "accepted.json"
    assert main(["rescore", str(original), "--data", str(data_dir), "--relabel", "--out", str(accepted)]) == 0
    result = load(accepted)
    assert result["schema"] == "plan_accuracy_run_v4" and result["rescored"]["relabeled"] is True
    assert result["metrics"]["strict"]["overall"]["args_exact"] == round(1 / 3, 4)
    assert result["samples"][0]["also_accept"] == [[GEN]] and result["samples"][0]["expected"] == [GEN_APR]
    assert len(_Server.received) == requests  # 모델 재호출 없음

    old = load(original)  # 오류 분석 필드가 없는 이전(v2) run 모양
    old["schema"] = "plan_accuracy_run_v2"
    for name in ("strict", "lenient"):
        del old["metrics"][name]["confusion"], old["metrics"][name]["by_argument"]
    for sample in old["samples"]:
        del sample["also_accept"], sample["arg_mismatch"]
    (data_dir / "old.json").write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    _write_eval(data_dir, [GEN, REFUSE, GEN])
    upgraded = data_dir / "upgraded.json"
    assert main(["rescore", str(data_dir / "old.json"), "--data", str(data_dir), "--out", str(upgraded)]) == 0
    assert load(upgraded)["rescored"]["from_schema"] == "plan_accuracy_run_v2"
    assert load(upgraded)["metrics"]["strict"]["confusion"] == {
        "get_generation": {"(호출 없음)": 1, "get_generation": 1},
        "refuse:period_out_of_range": {"(호출 없음)": 1},
    }

    capsys.readouterr()
    assert main(["compare", str(data_dir / "old.json"), str(accepted)]) == 0
    markdown = capsys.readouterr().out
    assert "base<br>synthetic_eval<br>strict" in markdown and "## 혼동표 (strict" in markdown
    assert "`rescore`로 다시 채점" in markdown  # 이전 run 열
    assert "#1 q1 → 호출 없음" in markdown  # strict에서는 본문 호출을 인정하지 않는다

    report = data_dir / "examples.json"
    assert main(["examples", str(changed), "--tool", "get_generation", "--out", str(report)]) == 0
    text = capsys.readouterr().out
    assert "인자 불일치 2/2" in text and "(이 도구 호출 없음)" in text
    assert load(report)["patterns"] == {json.dumps(GEN["arguments"], sort_keys=True): 1, "(이 도구 호출 없음)": 1}


def test_eval_count_split_is_labelled_apart_from_the_default_eval(endpoint, data_dir, monkeypatch):
    """`--split eval_count`(개수 표현 평가 세트)는 dataset 이름·eval 버전 표기가 기본 평가와 구분된다."""
    _summary(data_dir, False)
    monkeypatch.setenv("EXT_LLM_BASE_URL", endpoint)
    monkeypatch.setenv("EXT_LLM_MODEL", "fake")
    monkeypatch.delenv("EXT_LLM_EXTRA_BODY", raising=False)
    _write_eval(data_dir, [GEN_APR, REFUSE])
    (data_dir / "eval_count.jsonl").write_text((data_dir / "eval.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    _write_eval(data_dir, [GEN, REFUSE, GEN])  # eval.jsonl은 다른 내용
    base, counted = data_dir / "base.json", data_dir / "count.json"
    assert main(["run", "--data", str(data_dir), "--label", "m", "--out", str(base)]) == 0
    assert main(["run", "--data", str(data_dir), "--split", "eval_count", "--label", "m", "--out", str(counted)]) == 0
    result = json.loads(counted.read_text(encoding="utf-8"))
    assert result["dataset"]["name"] == "synthetic_eval_count" and result["dataset"]["n"] == 2
    out = data_dir / "cmp.md"
    assert main(["compare", str(base), str(counted), "--out", str(out)]) == 0
    markdown = out.read_text(encoding="utf-8")
    sha = lambda name: hashlib.sha256((data_dir / name).read_bytes()).hexdigest()[:8]
    tools = hashlib.sha256((data_dir / "tools.json").read_bytes()).hexdigest()[:8]
    assert f"{sha('eval.jsonl')}·{tools}" in markdown and f"eval_count:{sha('eval_count.jsonl')}·{tools}" in markdown
    assert "synthetic_eval_count" in markdown and "eval 버전이 run마다 다르다" not in markdown
