import pytest

from watt_ai.core.config import ConfigError, llm_settings

ENV = ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "LLM_TEMPERATURE", "LLM_TOOL_MODEL", "LLM_COMPOSER_MODEL")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in (*ENV, "LLM_VERIFIER_MODEL", "LLM_TIMEOUT_S"):
        monkeypatch.delenv(name, raising=False)


def test_empty_env_disables_llm():
    settings = llm_settings()
    assert not settings.enabled
    assert settings.temperature == 0


def test_role_models_fall_back_to_base_model(monkeypatch):
    # 평가자는 LLM_* 4개만 넘길 수 있다 → 역할별 값이 없어도 기본 모델로 동작해야 한다
    monkeypatch.setenv("LLM_BASE_URL", "http://llm.example/v1/")
    monkeypatch.setenv("LLM_MODEL", "base-model")
    settings = llm_settings()
    assert settings.enabled and settings.base_url == "http://llm.example/v1"
    assert {role: settings.model_for(role) for role in ("tool", "composer", "verifier")} == {
        "tool": "base-model",
        "composer": "base-model",
        "verifier": "base-model",
    }


def test_role_model_overrides(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "base-model")
    monkeypatch.setenv("LLM_TOOL_MODEL", "tool-model")
    monkeypatch.setenv("LLM_COMPOSER_MODEL", "writer-model")
    settings = llm_settings()
    assert settings.model_for("tool") == "tool-model"
    assert settings.model_for("composer") == "writer-model"
    assert settings.model_for("verifier") == "base-model"


def test_unknown_role_is_rejected():
    with pytest.raises(ValueError):
        llm_settings().model_for("planner")


def test_require_names_every_empty_variable():
    with pytest.raises(ConfigError) as error:
        llm_settings().require()
    assert "LLM_BASE_URL" in str(error.value) and "LLM_MODEL" in str(error.value)


def test_require_names_only_the_missing_variable(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://llm.example/v1")
    with pytest.raises(ConfigError) as error:
        llm_settings().require()
    assert "LLM_MODEL" in str(error.value) and "LLM_BASE_URL" not in str(error.value)


def test_require_accepts_role_model_without_base_model(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://llm.example/v1")
    monkeypatch.setenv("LLM_TOOL_MODEL", "tool-model")
    assert llm_settings().require("tool").model_for("tool") == "tool-model"
    with pytest.raises(ConfigError):
        llm_settings().require("composer")


def test_require_does_not_demand_api_key_or_temperature(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://llm.example/v1")
    monkeypatch.setenv("LLM_MODEL", "base-model")
    assert llm_settings().require().enabled
