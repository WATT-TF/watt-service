"""OpenAI 호환 클라이언트: 요청 본문, 접속 실패·시간 초과·형식 불량 구별(DEC-20261027-03 예비 경로 발동 조건).

실제 소켓으로 확인한다 — 로컬 HTTP 서버(응답 지연·오류 코드·깨진 본문)와 닫힌 포트(연결 거부).
"""

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from watt_ai.core.config import LLMSettings
from watt_ai.core.llm import LLMError, OpenAIChatClient

TOOLS = [{"type": "function", "function": {"name": "get_x", "parameters": {"type": "object", "properties": {}}}}]
MESSAGES = [{"role": "user", "content": "합성 질문"}]


def settings(base_url, *, timeout_s=5.0, api_key="", role_models=None):
    return LLMSettings(
        base_url=base_url,
        model="base-model",
        api_key=api_key,
        temperature=0.0,
        timeout_s=timeout_s,
        role_models=role_models or {},
    )


def ok_body(message):
    return json.dumps({"choices": [{"message": message}]}).encode()


class Server:
    """요청마다 `respond(handler)`를 부른다. 받은 요청은 `requests`에 남긴다."""

    def __init__(self, respond):
        server = self
        self.requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                server.requests.append(
                    {"path": self.path, "headers": dict(self.headers), "body": json.loads(self.rfile.read(length))}
                )
                respond(self)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base_url = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def reply_with(status, body, delay=0.0):
    def respond(handler):
        if delay:
            time.sleep(delay)
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        try:
            handler.wfile.write(body)
        except OSError:  # 클라이언트가 시간 초과로 먼저 끊은 경우
            pass

    return respond


@pytest.fixture
def serve():
    servers = []

    def start(respond):
        server = Server(respond)
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.close()


def closed_port_url():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return f"http://127.0.0.1:{port}/v1"


def test_requires_configured_settings():
    with pytest.raises(ValueError):
        OpenAIChatClient(settings(""))


def test_role_selects_model_via_model_for():
    s = settings("http://llm.invalid/v1", role_models={"tool": "tool-model"})
    assert OpenAIChatClient(s, role="tool").model == "tool-model"
    assert OpenAIChatClient(s, role="composer").model == "base-model"


def test_payload_sends_temperature_and_tools():
    client = OpenAIChatClient(settings("http://llm.invalid/v1"))
    body = client.payload(MESSAGES, TOOLS)
    assert body["temperature"] == 0.0 and body["model"] == "base-model"
    assert body["tools"] == TOOLS and body["tool_choice"] == "auto" and body["stream"] is False
    assert "tools" not in client.payload(MESSAGES, [])


def test_success_reads_tool_calls_and_sends_auth(serve):
    message = {
        "content": "",
        "tool_calls": [{"function": {"name": "get_x", "arguments": json.dumps({"a": 1})}}],
    }
    server = serve(reply_with(200, ok_body(message)))
    reply = OpenAIChatClient(settings(server.base_url, api_key="k")).complete(MESSAGES, TOOLS)
    assert [(c.name, dict(c.arguments)) for c in reply.calls] == [("get_x", {"a": 1})]
    assert reply.source == "tool_calls" and reply.model == "base-model" and reply.latency_s >= 0
    (request,) = server.requests
    assert request["path"] == "/v1/chat/completions"
    assert request["headers"]["Authorization"] == "Bearer k"
    assert request["body"]["tools"] == TOOLS


def test_no_auth_header_without_key(serve):
    server = serve(reply_with(200, ok_body({"content": "도구 없음"})))
    reply = OpenAIChatClient(settings(server.base_url)).complete(MESSAGES, TOOLS)
    assert reply.calls == () and reply.source == "none"  # 빈 계획은 오류가 아니다
    assert "Authorization" not in server.requests[0]["headers"]


def test_connection_refused_is_connection_failure():
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings(closed_port_url(), timeout_s=2)).complete(MESSAGES, TOOLS)
    assert caught.value.reason == "connection"


def test_unresolvable_host_is_connection_failure():
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings("http://watt-llm.invalid/v1", timeout_s=2)).complete(MESSAGES, TOOLS)
    assert caught.value.reason in ("connection", "timeout")  # DNS 환경에 따라 시간 초과로 보일 수 있다


def test_http_error_is_connection_failure_with_status(serve):
    server = serve(reply_with(404, b'{"error":"model not found"}'))
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings(server.base_url)).complete(MESSAGES, TOOLS)
    assert caught.value.reason == "connection" and caught.value.status == 404
    assert "model not found" in str(caught.value)


def test_slow_server_times_out(serve):
    server = serve(reply_with(200, ok_body({"content": ""}), delay=1.0))
    started = time.perf_counter()
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings(server.base_url, timeout_s=0.2)).complete(MESSAGES, TOOLS)
    assert caught.value.reason == "timeout"
    assert time.perf_counter() - started < 0.9  # 서버 지연을 다 기다리지 않는다


def test_call_timeout_takes_min_of_setting_and_remaining(serve):
    server = serve(reply_with(200, ok_body({"content": ""}), delay=1.0))
    client = OpenAIChatClient(settings(server.base_url, timeout_s=30))
    assert client.effective_timeout(None) == 30 and client.effective_timeout(0.2) == 0.2
    assert client.effective_timeout(99) == 30
    with pytest.raises(LLMError) as caught:
        client.complete(MESSAGES, TOOLS, timeout_s=0.2)
    assert caught.value.reason == "timeout"


def test_no_remaining_time_skips_call(serve):
    server = serve(reply_with(200, ok_body({"content": ""})))
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings(server.base_url)).complete(MESSAGES, TOOLS, timeout_s=0)
    assert caught.value.reason == "timeout" and server.requests == []


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b'{"choices": []}',
        json.dumps(
            {"choices": [{"message": {"tool_calls": [{"function": {"name": "x", "arguments": "{"}}]}}]}
        ).encode(),
        json.dumps({"choices": [{"message": {"tool_calls": [{"function": {"arguments": "{}"}}]}}]}).encode(),
    ],
    ids=["not-json", "no-choices", "broken-arguments", "no-name"],
)
def test_malformed_response_is_bad_response(serve, body):
    server = serve(reply_with(200, body))
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings(server.base_url)).complete(MESSAGES, TOOLS)
    assert caught.value.reason == "bad_response"


def test_error_message_hides_key_and_address():
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings(closed_port_url(), api_key="secret-key", timeout_s=2)).complete(MESSAGES, TOOLS)
    text = str(caught.value)
    assert "secret-key" not in text and "127.0.0.1" not in text
