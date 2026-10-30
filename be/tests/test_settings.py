import pytest

from watt_be.settings import SettingsError, check_startup, load_settings


def test_ext_llm_and_db_from_env(monkeypatch):
    monkeypatch.setenv("EXT_LLM_BASE_URL", "http://ext.invalid/v1/")
    monkeypatch.setenv("EXT_LLM_MODEL", "ext-model")
    monkeypatch.setenv("WATT_APP_DB_PASSWORD", "pw")
    settings = load_settings()
    assert settings.ext_llm.base_url == "http://ext.invalid/v1" and settings.ext_llm.model == "ext-model"
    assert settings.db.enabled and settings.db.user == "watt_app"
    check_startup(settings)


def test_startup_stops_without_ext_model(monkeypatch):
    # 확장 모델이 비면 채점 모델(LLM_MODEL)로 넘어가지 않고 멈춘다
    monkeypatch.setenv("EXT_LLM_BASE_URL", "http://ext.invalid/v1")
    monkeypatch.delenv("EXT_LLM_MODEL", raising=False)
    monkeypatch.setenv("LLM_MODEL", "grading-model")
    with pytest.raises(SettingsError):
        check_startup(load_settings())


def test_db_disabled_without_password(monkeypatch):
    monkeypatch.delenv("WATT_APP_DB_PASSWORD", raising=False)
    assert not load_settings().db.enabled
