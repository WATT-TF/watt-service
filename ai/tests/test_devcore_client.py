"""개발용 core 클라이언트(`ext.devcore.client`): 응답 파싱·요청 본문·접속 실패. LLM 서버 없이 가짜 HTTP 서버로 본다."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from watt_ai.ext.config import ext_llm_settings
from watt_ai.ext.devcore.client import LLMError, OpenAIChatClient, parse_message


def _tool_call(name, arguments):
    return {"type": "function", "function": {"name": name, "arguments": arguments}}


def test_tool_calls_with_json_string_arguments():
    reply = parse_message({"tool_calls": [_tool_call("get_smp", '{"kind": "육지"}'), _tool_call("refuse", {})]})
    assert reply.source == "tool_calls"
    assert [(c.name, dict(c.arguments)) for c in reply.calls] == [("get_smp", {"kind": "육지"}), ("refuse", {})]


def test_calls_left_in_content_are_parsed_and_marked():
    content = '<think>생각</think><tool_call>{"name": "list_facilities", "arguments": {}}</tool_call>'
    reply = parse_message({"content": content, "reasoning": "abc"})
    assert reply.source == "content" and reply.calls[0].name == "list_facilities"
    assert reply.reasoning_chars == 3


@pytest.mark.parametrize(
    ("message", "source"),
    [
        ({"content": "도구 없이 답했다"}, "none"),
        ({"tool_calls": [_tool_call("get_smp", "{깨진 json")]}, "invalid"),
        ({"tool_calls": [_tool_call("get_smp", "[1, 2]")]}, "invalid"),
    ],
)
def test_no_or_broken_calls(message, source):
    reply = parse_message(message)
    assert reply.source == source and reply.calls == ()
    assert (reply.error is not None) == (source == "invalid")


def _settings(url="http://127.0.0.1:9/v1", **extra):
    env = {"EXT_LLM_BASE_URL": url, "EXT_LLM_MODEL": "m", **extra}
    return ext_llm_settings(env)


def test_payload_turns_thinking_off_unless_extra_body_says_otherwise():
    plain = OpenAIChatClient(_settings()).payload([{"role": "user", "content": "q"}], [])
    assert plain["chat_template_kwargs"] == {"enable_thinking": False} and plain["tool_choice"] == "auto"
    extra = '{"reasoning_effort": "none", "chat_template_kwargs": {"enable_thinking": true}}'
    body = OpenAIChatClient(_settings(EXT_LLM_EXTRA_BODY=extra)).payload([], [])
    assert body["reasoning_effort"] == "none" and body["chat_template_kwargs"] == {"enable_thinking": True}


def test_requires_endpoint_and_model():
    with pytest.raises(ValueError):
        OpenAIChatClient(ext_llm_settings({}))


class _Server:
    def __init__(self, response: dict):
        received = self.received = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(
                    (
                        self.path,
                        self.headers.get("Authorization"),
                        json.loads(self.rfile.read(int(self.headers["Content-Length"]))),
                    )
                )
                body = json.dumps(response).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_port}/v1"

    def close(self):
        self.httpd.shutdown()


def test_complete_posts_to_chat_completions_and_parses_reply():
    server = _Server({"choices": [{"message": {"tool_calls": [_tool_call("get_smp", "{}")]}}]})
    try:
        client = OpenAIChatClient(_settings(server.url, EXT_LLM_API_KEY="k"))
        reply = client.complete([{"role": "user", "content": "q"}], [{"type": "function"}])
    finally:
        server.close()
    path, auth, body = server.received[0]
    assert path == "/v1/chat/completions" and auth == "Bearer k" and body["model"] == "m"
    assert reply.source == "tool_calls" and reply.latency_s >= 0


def test_reply_without_message_is_llm_error():
    server = _Server({"choices": []})
    try:
        with pytest.raises(LLMError):
            OpenAIChatClient(_settings(server.url)).complete([], [])
    finally:
        server.close()


def test_connection_failure_is_llm_error():
    with pytest.raises(LLMError):
        OpenAIChatClient(_settings(EXT_LLM_TIMEOUT_S="1")).complete([], [])
