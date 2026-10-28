"""Qwen3 chat template(tools 포맷)으로 학습 샘플을 렌더링한다.

- 도구 선언은 Qwen3 템플릿처럼 `<tools>` 안에 한 줄에 하나씩 `tojson`(ensure_ascii=False)으로 넣는다.
- 정답은 `<tool_call>\\n{"name": …, "arguments": …}\\n</tool_call>`. RNGD 서빙의
  `--tool-call-parser hermes`가 읽는 형식과 같다(ai/serving/rngd/README.md 1절).
- thinking: False면 프롬프트 끝에 빈 `<think>` 블록이 붙는다(서빙 `enable_thinking: false`와 같은 문자열).
  True면 빈 `<think>` 블록이 정답(completion) 쪽에 들어간다. 학습·서빙에서 같은 값을 써야 한다.
- prompt + completion + "\\n"은 `tokenizer.apply_chat_template(messages, tools=…, enable_thinking=…)`와 같아야 한다.
  completion은 `<|im_end|>`로 끝난다(TRL이 EOS를 덧붙이지 않게 마지막 줄바꿈은 뺀다). 학습 스크립트가 이 일치를 확인한다.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from .templates import Call

IM_START, IM_END = "<|im_start|>", "<|im_end|>"
EMPTY_THINK = "<think>\n\n</think>\n\n"
_TOOLS_HEADER = (
    "# Tools\n\nYou may call one or more functions to assist with the user query.\n\n"
    "You are provided with function signatures within <tools></tools> XML tags:\n<tools>"
)
_TOOLS_FOOTER = (
    "\n</tools>\n\nFor each function call, return a json object with function name and arguments within "
    '<tool_call></tool_call> XML tags:\n<tool_call>\n{"name": <function-name>, "arguments": <args-json-object>}\n'
    "</tool_call>"
)


def _tojson(value: Any) -> str:
    """HF 채팅 템플릿의 `tojson` 필터와 같은 직렬화."""
    return json.dumps(value, ensure_ascii=False)


def render_prompt(system: str, tools: Sequence[dict[str, Any]], question: str, *, thinking: bool) -> str:
    tool_lines = "".join("\n" + _tojson(tool) for tool in tools)
    system_text = (system + "\n\n" if system else "") + _TOOLS_HEADER + tool_lines + _TOOLS_FOOTER
    prompt = f"{IM_START}system\n{system_text}{IM_END}\n{IM_START}user\n{question}{IM_END}\n{IM_START}assistant\n"
    return prompt if thinking else prompt + EMPTY_THINK


def render_tool_calls(calls: Sequence[Call]) -> str:
    return "\n".join(
        '<tool_call>\n{"name": "' + c.name + '", "arguments": ' + _tojson(c.arguments) + "}\n</tool_call>"
        for c in calls
    )


def render_completion(calls: Sequence[Call], *, thinking: bool) -> str:
    return (EMPTY_THINK if thinking else "") + render_tool_calls(calls) + IM_END


def messages(system: str, question: str, calls: Sequence[Call]) -> list[dict[str, Any]]:
    """OpenAI 형식 대화(학습 스크립트의 템플릿 일치 확인·서빙 재현용)."""
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": question},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"type": "function", "function": {"name": c.name, "arguments": c.arguments}} for c in calls],
        },
    ]
