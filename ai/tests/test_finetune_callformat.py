"""도구 호출 텍스트 형식: 정답 렌더링 → 본문 파싱이 같은 호출로 돌아오는지(형식별), 깨진 본문은 오류."""

import pytest

from watt_ai.ext.finetune.callformat import CALL_FORMATS, Gemma4, Granite, Hermes, Llama3Json, Mistral
from watt_ai.ext.finetune.templates import Call

GEN = Call("get_generation", {"start_date": "2024-03", "end_date": "2024-05", "facility_ids": ["가람 #1", "AA-X02"]})
SMP = Call("get_smp", {"kind": "최대", "limit": 3, "include_hourly": False})


@pytest.mark.parametrize("name", sorted(CALL_FORMATS))
def test_render_then_parse_roundtrip(name):
    fmt = CALL_FORMATS[name]
    calls = [GEN] if name in ("llama3_json",) else [GEN, SMP]
    assert fmt.parse(fmt.render(calls)) == [(c.name, c.arguments) for c in calls]
    assert fmt.parse("도구 없이 답했다") is None


def test_exact_strings():
    assert Hermes().render([SMP]) == (
        '<tool_call>\n{"name": "get_smp", "arguments": {"kind": "최대", "limit": 3, "include_hourly": false}}\n</tool_call>'
    )
    assert Llama3Json().render([SMP]) == (
        '{"name": "get_smp", "parameters": {"kind": "최대", "limit": 3, "include_hourly": false}}'
    )
    assert Granite().render([SMP]) == (
        '<|tool_call|>[{"name": "get_smp", "arguments": {"kind": "최대", "limit": 3, "include_hourly": false}}]'
    )
    assert Mistral().render([SMP, GEN]).startswith('[TOOL_CALLS][{"name": "get_smp", "arguments": {"kind": "최대"')
    assert (
        Gemma4().render([SMP])
        == '<|tool_call>call:get_smp{kind:<|"|>최대<|"|>,limit:3,include_hourly:false}<tool_call|>'
    )


def test_llama_renders_one_call_only_and_reads_python_tag():
    with pytest.raises(ValueError, match="1개"):
        Llama3Json().render([GEN, SMP])
    assert Llama3Json().parse('<|python_tag|>{"name": "refuse", "parameters": {"reason": "x"}}') == [
        ("refuse", {"reason": "x"})
    ]


def test_gemma_nested_values_and_strings_with_delimiters():
    call = Call("f", {"o": {"a": [1, "b,c}"], "n": None}, "s": "x:y"})
    assert Gemma4().parse(Gemma4().render([call])) == [("f", call.arguments)]


@pytest.mark.parametrize(
    ("name", "broken"),
    [
        ("hermes", "<tool_call>{깨짐}</tool_call>"),
        ("llama3_json", '{"name": "f", "parameters": [1]}'),
        ("granite", "<|tool_call|>[{깨짐"),
        ("gemma4", '<|tool_call>call:f{a:<|"|>열림}<tool_call|>'),
    ],
)
def test_broken_content_raises(name, broken):
    with pytest.raises(ValueError):
        CALL_FORMATS[name].parse(broken)
