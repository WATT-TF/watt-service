"""응답 `message` → 도구 호출 파싱(순수 함수)."""

import json

import pytest

from watt_ai.core.llm import MalformedReply, parse_message, parse_response


def test_tool_calls_with_string_and_object_arguments():
    message = {
        "tool_calls": [
            {"function": {"name": "a", "arguments": json.dumps({"x": 1})}},
            {"function": {"name": "b", "arguments": {"y": "z"}}},
            {"function": {"name": "c", "arguments": ""}},
        ]
    }
    reply = parse_message(message, "m", 0.5)
    assert [(c.name, dict(c.arguments)) for c in reply.calls] == [("a", {"x": 1}), ("b", {"y": "z"}), ("c", {})]
    assert reply.source == "tool_calls" and reply.model == "m" and reply.latency_s == 0.5


def test_content_fallback_ignores_think_block():
    content = (
        '<think><tool_call>{"name": "ignored"}</tool_call></think>'
        '<tool_call>{"name": "a", "arguments": {"x": 1}}</tool_call>'
    )
    reply = parse_message({"content": content}, "m")
    assert [c.name for c in reply.calls] == ["a"] and reply.source == "content"


def test_plain_text_is_empty_plan():
    reply = parse_message({"content": "도구가 필요 없다", "reasoning": "abc"}, "m")
    assert reply.calls == () and reply.source == "none" and reply.reasoning_chars == 3


def test_arguments_are_read_only():
    reply = parse_message({"tool_calls": [{"function": {"name": "a", "arguments": {"x": 1}}}]}, "m")
    with pytest.raises(TypeError):
        reply.calls[0].arguments["x"] = 2  # type: ignore[index]


@pytest.mark.parametrize(
    "message",
    [
        {"tool_calls": [{"function": {"name": "a", "arguments": "[1, 2]"}}]},
        {"tool_calls": [{"function": {"name": "", "arguments": "{}"}}]},
        {"tool_calls": [{"no_function": {}}]},
        {"content": "<tool_call>{broken</tool_call>"},
        {"content": 3},
    ],
)
def test_malformed_message_raises(message):
    with pytest.raises(MalformedReply):
        parse_message(message, "m")


@pytest.mark.parametrize("data", [{}, {"choices": []}, {"choices": [{"message": "x"}]}, []])
def test_malformed_response_raises(data):
    with pytest.raises(MalformedReply):
        parse_response(data, "m", 0.0)
