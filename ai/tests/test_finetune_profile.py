"""모델 프로필: 저장소의 프로필 파일이 모두 읽히고, Qwen3 본 경로 값이 이전 하드코딩 값과 같은지, 잘못된 값은 멈추는지."""

import pytest

from watt_ai.ext.finetune.profile import DEFAULT_PROFILE, ProfileError, load_profile, parse_profile, profile_names


def _data(**render):
    base = {
        "mode": "chat_template",
        "call_format": "hermes",
        "end_of_turn": "<e>",
        "template_suffix": "",
        "parallel_calls": True,
        "template_renders_tool_calls": True,
        "thinking_kwarg": "",
    }
    return {"name": "x", "hf_id": "o/x", "render": {**base, **render}, "serve": {"tool_call_parser": "hermes"}}


@pytest.mark.parametrize("name", profile_names())
def test_every_profile_file_loads(name):
    profile = load_profile(name)
    assert profile.name == name and profile.serve.tool_call_parser


def test_candidates_are_present():
    assert {"qwen3-8b", "llama31-8b", "granite33-8b", "gemma4-e4b"} <= set(profile_names())


def test_qwen_profile_matches_previous_hardcoded_values():
    qwen = load_profile(DEFAULT_PROFILE)
    assert qwen.render.mode == "qwen3_builtin" and qwen.render.call_format == "hermes"
    assert (qwen.serve.tool_call_parser, qwen.serve.reasoning_parser) == ("hermes", "qwen3")
    assert qwen.fp8_reference == "Qwen/Qwen3-8B-FP8" and qwen.unverified == ()
    for thinking in (False, True):
        assert qwen.chat_template_kwargs(thinking=thinking) == {"enable_thinking": thinking}
        render = qwen.summary_render(thinking=thinking, prompt_version="plan_v0")
        assert {k: render[k] for k in ("format", "thinking", "prompt_version")} == {
            "format": "qwen3_chat_template_tools",
            "thinking": thinking,
            "prompt_version": "plan_v0",
        }
        assert render["template_suffix"] == "\n" and render["template_renders_tool_calls"] is True


def test_models_without_thinking_key_send_only_template_kwargs():
    llama = load_profile("llama31-8b")
    assert llama.chat_template_kwargs(thinking=False) == {"date_string": "26 Jul 2024"}
    with pytest.raises(ProfileError, match="thinking"):
        llama.chat_template_kwargs(thinking=True)
    assert load_profile("granite33-8b").chat_template_kwargs(thinking=False) == {}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"mode": "other"}, "render.mode"),
        ({"call_format": "없는형식"}, "등록돼 있지 않다"),
        ({"mode": "qwen3_builtin", "call_format": "granite"}, "hermes"),
        ({"parallel_calls": "yes"}, "bool"),
    ],
)
def test_invalid_values_stop(change, message):
    with pytest.raises(ProfileError, match=message):
        parse_profile(_data(**change))


def test_missing_profile_and_name_mismatch(tmp_path):
    with pytest.raises(ProfileError, match="프로필 없음"):
        load_profile("없는모델", tmp_path)
    (tmp_path / "y.toml").write_text(
        'name = "x"\nhf_id = "o/x"\n[render]\nmode = "chat_template"\ncall_format = "hermes"\nend_of_turn = ""\n'
        'template_suffix = ""\nparallel_calls = true\ntemplate_renders_tool_calls = true\nthinking_kwarg = ""\n'
        '[serve]\ntool_call_parser = "hermes"\n',
        encoding="utf-8",
    )
    with pytest.raises(ProfileError, match="파일 이름"):
        load_profile("y", tmp_path)
