"""ai/serving/rngd/bench.py·report.py·power.py 테스트. 가짜 로컬 HTTP 서버로 스트리밍·도구 호출을 본다."""

import importlib.util
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

RNGD = Path(__file__).resolve().parents[1] / "serving" / "rngd"


def _load(name: str):
    sys.path.insert(0, str(RNGD))
    spec = importlib.util.spec_from_file_location(name, RNGD / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def bench():
    return _load("bench")


@pytest.fixture(scope="module")
def report():
    return _load("report")


@pytest.fixture(scope="module")
def power():
    return _load("power")


class _FakeHandler(BaseHTTPRequestHandler):
    received: list = []

    def log_message(self, *_args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _FakeHandler.received.append(body)
        if body.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for piece in ["가", "나", "다"]:
                event = {"choices": [{"delta": {"content": piece}}]}
                self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
            self.wfile.write(b'data: {"choices": [], "usage": {"completion_tokens": 3}}\n\n')
            self.wfile.write(b"data: [DONE]\n\n")
            return
        call = {"function": {"name": "lookup_daily_total", "arguments": json.dumps({"site": "s", "date": "d"})}}
        payload = {"choices": [{"message": {"content": None, "tool_calls": [call]}}]}
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture()
def target(bench):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _FakeHandler.received = []
    yield bench.Target(
        base_url=f"http://127.0.0.1:{server.server_port}/v1",
        model="fake-model",
        api_key="",
        label="fake",
        device="none",
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    server.shutdown()
    server.server_close()


def test_parse_sse_line(bench):
    assert bench.parse_sse_line(b'data: {"a": 1}\n') == {"a": 1}
    assert bench.parse_sse_line(b"data: [DONE]\n") is None
    assert bench.parse_sse_line(b": keep-alive\n") is None


def test_stream_once_counts_usage_and_sends_extra_body(bench, target):
    sample = bench.stream_once(target, "합성 프롬프트", max_tokens=8, timeout=10)
    assert sample.ok and sample.output_tokens == 3
    assert 0 <= sample.ttft_s <= sample.total_s
    assert _FakeHandler.received[0]["chat_template_kwargs"] == {"enable_thinking": False}


def test_tool_call_once_success(bench, target):
    result = bench.tool_call_once(target, timeout=10)
    assert result["ok"] is True and result["name"] == "lookup_daily_total"


def test_judge_tool_call_failures(bench):
    assert bench.judge_tool_call({"content": "그냥 답"})["ok"] is False
    bad_args = {"tool_calls": [{"function": {"name": "lookup_daily_total", "arguments": "{"}}]}
    assert bench.judge_tool_call(bad_args)["ok"] is False
    missing = {"tool_calls": [{"function": {"name": "lookup_daily_total", "arguments": '{"site": "s"}'}}]}
    assert bench.judge_tool_call(missing)["ok"] is False


def test_unreachable_server_is_error_sample(bench):
    dead = bench.Target("http://127.0.0.1:9/v1", "m", "", "x", "none", {})
    sample = bench.stream_once(dead, "p", max_tokens=4, timeout=2)
    assert sample.ok is False and sample.error


def test_aggregate_and_summary(bench, report, tmp_path):
    samples = [
        bench.Sample(ok=True, ttft_s=0.1, total_s=1.1, output_tokens=11),
        bench.Sample(ok=True, ttft_s=0.3, total_s=2.3, output_tokens=21),
        bench.Sample(ok=False, error="TimeoutError"),
    ]
    level = report.aggregate(2, samples, wall_s=2.0, power_summary={"avg_w": 16.0, "max_w": 20.0, "n": 2})
    assert level["errors"] == 1 and level["output_tokens"] == 32
    assert level["throughput_tps"] == 16.0 and level["tokens_per_joule"] == 1.0
    assert level["decode_tps_p50"] == 10.0

    result = {
        "label": "npu-test",
        "model": "m",
        "measured_at": "t",
        "idle_power_w": 5.0,
        "tool_call": {"ok": True},
        "levels": [level],
    }
    (tmp_path / "a.json").write_text(json.dumps(result), encoding="utf-8")
    table = report.summary_markdown(sorted(tmp_path.glob("*.json")))
    lines = table.splitlines()
    assert lines[1].count("---") == lines[0].count("|") - 1
    assert "| npu-test | m | 2 |" in table and "1/3" in table and "성공" in table
    assert report.summary_markdown([]) == "(결과 JSON 없음)"


def test_main_summary_option(bench, tmp_path, capsys):
    assert bench.main(["--summary", "--out", str(tmp_path)]) == 0
    assert "결과 JSON 없음" in capsys.readouterr().out


def test_parse_watts(power):
    gpu = "0, 71.25 W\n1, 68.75 W\n"
    assert power.parse_watts(gpu) == 140.0
    npu = "| npu4 | 40.5 W |\n| npu5 | 39.5 W |\n| npu0 | 99.0 W |\n"
    assert power.parse_watts(npu, match=r"npu[4-7]") == 80.0
    assert power.parse_watts("전력 정보 없음") is None


def test_resolve_command_missing_binary(power):
    assert power.resolve_command("npu", "definitely-not-a-real-binary-xyz") is None
    assert power.resolve_command("none") is None
