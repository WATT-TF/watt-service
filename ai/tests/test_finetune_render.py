"""Qwen3 tools 포맷 렌더링 고정 샘플. 문자열이 바뀌면 서빙(hermes 파서·enable_thinking)과 다시 맞춰야 한다."""

import json
import re

from watt_ai.ext.finetune.render import messages, render_completion, render_prompt, render_tool_calls
from watt_ai.ext.finetune.templates import Call

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_total",
            "description": "기간 합계",
            "parameters": {
                "type": "object",
                "properties": {"start_date": {"type": "string"}, "end_date": {"type": "string"}},
                "required": ["start_date", "end_date"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "refuse",
            "description": "거부",
            "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]},
        },
    },
]

_HEADER = (
    "<|im_start|>system\n시스템\n\n# Tools\n\nYou may call one or more functions to assist with the user query.\n\n"
    "You are provided with function signatures within <tools></tools> XML tags:\n<tools>\n"
    '{"type": "function", "function": {"name": "get_total", "description": "기간 합계", "parameters": '
    '{"type": "object", "properties": {"start_date": {"type": "string"}, "end_date": {"type": "string"}}, '
    '"required": ["start_date", "end_date"]}}}\n'
    '{"type": "function", "function": {"name": "refuse", "description": "거부", "parameters": '
    '{"type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]}}}\n'
    "</tools>\n\nFor each function call, return a json object with function name and arguments within "
    '<tool_call></tool_call> XML tags:\n<tool_call>\n{"name": <function-name>, "arguments": <args-json-object>}\n'
    "</tool_call><|im_end|>\n"
)


def test_single_call_thinking_off():
    call = Call("get_total", {"start_date": "2024-03", "end_date": "2024-05"})
    prompt = render_prompt("시스템", TOOLS, "가람 설비 3~5월 합계", thinking=False)
    completion = render_completion([call], thinking=False)

    assert prompt == _HEADER + (
        "<|im_start|>user\n가람 설비 3~5월 합계<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )
    assert completion == (
        '<tool_call>\n{"name": "get_total", "arguments": {"start_date": "2024-03", "end_date": "2024-05"}}\n'
        "</tool_call><|im_end|>"
    )


def test_two_calls_are_newline_separated():
    calls = [
        Call("get_total", {"start_date": "2024-01", "end_date": "2024-01"}),
        Call("get_total", {"start_date": "2025-01", "end_date": "2025-01"}),
    ]
    assert render_completion(calls, thinking=False) == (
        '<tool_call>\n{"name": "get_total", "arguments": {"start_date": "2024-01", "end_date": "2024-01"}}\n'
        "</tool_call>\n"
        '<tool_call>\n{"name": "get_total", "arguments": {"start_date": "2025-01", "end_date": "2025-01"}}\n'
        "</tool_call><|im_end|>"
    )


def test_thinking_on_moves_empty_think_block_into_completion():
    call = Call("refuse", {"reason": "기간 밖"})
    prompt = render_prompt("시스템", TOOLS, "2030년 합계", thinking=True)
    completion = render_completion([call], thinking=True)

    assert prompt.endswith("<|im_start|>assistant\n")
    assert completion == (
        '<think>\n\n</think>\n\n<tool_call>\n{"name": "refuse", "arguments": {"reason": "기간 밖"}}\n</tool_call><|im_end|>'
    )
    # 두 모드의 전체 문자열(프롬프트 + 정답)은 같다: 빈 think 블록이 어느 쪽에서 학습되는지만 다르다
    assert prompt + completion == render_prompt("시스템", TOOLS, "2030년 합계", thinking=False) + render_completion(
        [call], thinking=False
    )


def test_tool_calls_parse_like_hermes_parser():
    calls = [Call("get_total", {"start_date": "2024-03-01", "end_date": "2024-03-07"}), Call("refuse", {"reason": "x"})]
    bodies = re.findall(r"<tool_call>(.*?)</tool_call>", render_tool_calls(calls), re.DOTALL)
    assert [json.loads(body) for body in bodies] == [{"name": c.name, "arguments": c.arguments} for c in calls]


def test_messages_carry_tool_calls_for_template_check():
    call = Call("refuse", {"reason": "x"})
    conversation = messages("시스템", "질문", [call])
    assert [m["role"] for m in conversation] == ["system", "user", "assistant"]
    assert conversation[2]["tool_calls"] == [
        {"type": "function", "function": {"name": "refuse", "arguments": {"reason": "x"}}}
    ]
