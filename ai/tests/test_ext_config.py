"""확장 경로 LLM 설정(EXT_LLM_*)."""

import pytest

from watt_ai.ext.config import ext_llm_settings


def test_reads_ext_variables_and_falls_back_for_temperature():
    settings = ext_llm_settings(
        {"EXT_LLM_BASE_URL": "http://pod:8000/v1/", "EXT_LLM_MODEL": "m", "LLM_TEMPERATURE": "0.3", "LLM_MODEL": "x"}
    )
    assert (settings.base_url, settings.model, settings.temperature, settings.timeout_s) == (
        "http://pod:8000/v1",
        "m",
        0.3,
        120,
    )
    assert settings.enabled and settings.extra_body == {}
    assert ext_llm_settings({"EXT_LLM_TEMPERATURE": "0", "LLM_TEMPERATURE": "0.7"}).temperature == 0


def test_does_not_borrow_grading_endpoint():
    settings = ext_llm_settings({"LLM_BASE_URL": "http://grading/v1", "LLM_MODEL": "g"})
    assert not settings.enabled and settings.base_url == "" and settings.model == ""


def test_extra_body_must_be_a_json_object():
    assert ext_llm_settings({"EXT_LLM_EXTRA_BODY": '{"top_p": 0.9}'}).extra_body == {"top_p": 0.9}
    with pytest.raises(ValueError):
        ext_llm_settings({"EXT_LLM_EXTRA_BODY": "[1]"})
