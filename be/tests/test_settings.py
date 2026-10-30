import pytest

from watt_be.settings import SettingsError, check_startup, load_settings


def test_ext_llm_and_db_from_env(monkeypatch):
    monkeypatch.setenv("EXT_LLM_BASE_URL", "http://ext.invalid/v1/")
    monkeypatch.setenv("EXT_LLM_MODEL", "ext-model")
    monkeypatch.setenv("WATT_APP_DB_PASSWORD", "pw")
    monkeypatch.setenv("WATT_SESSION_SECRET", "x" * 32)
    settings = load_settings()
    assert settings.ext_llm.base_url == "http://ext.invalid/v1" and settings.ext_llm.model == "ext-model"
    assert settings.db.enabled and settings.db.user == "watt_app"
    check_startup(settings)


def test_startup_stops_without_ext_model(monkeypatch):
    # 확장 모델이 비면 채점 모델(LLM_MODEL)로 넘어가지 않고 멈춘다
    monkeypatch.setenv("EXT_LLM_BASE_URL", "http://ext.invalid/v1")
    monkeypatch.delenv("EXT_LLM_MODEL", raising=False)
    monkeypatch.setenv("LLM_MODEL", "grading-model")
    monkeypatch.setenv("WATT_SESSION_SECRET", "x" * 32)
    with pytest.raises(SettingsError):
        check_startup(load_settings())


def test_db_disabled_without_password(monkeypatch):
    monkeypatch.delenv("WATT_APP_DB_PASSWORD", raising=False)
    assert not load_settings().db.enabled


def _base_env(monkeypatch):
    monkeypatch.setenv("EXT_LLM_BASE_URL", "http://ext.invalid/v1")
    monkeypatch.setenv("EXT_LLM_MODEL", "ext-model")


def test_session_mode_needs_long_secret(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.delenv("WATT_AUTH_MODE", raising=False)
    monkeypatch.setenv("WATT_SESSION_SECRET", "short")
    with pytest.raises(SettingsError):
        check_startup(load_settings())
    monkeypatch.setenv("WATT_SESSION_SECRET", "x" * 32)
    settings = load_settings()
    check_startup(settings)
    assert settings.auth.mode == "session" and settings.auth.session_hours == 8 and not settings.auth.cookie_secure


def test_dev_mode_needs_dev_user(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.setenv("WATT_AUTH_MODE", "dev")
    monkeypatch.delenv("WATT_DEV_USER", raising=False)
    with pytest.raises(SettingsError):
        check_startup(load_settings())


def test_unknown_auth_mode_stops(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.setenv("WATT_AUTH_MODE", "none")
    with pytest.raises(SettingsError):
        check_startup(load_settings())
