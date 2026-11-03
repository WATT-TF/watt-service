from watt_ai.eval import model_compare_run as mcr


def test_slug_keeps_tag_readable_and_path_safe():
    assert mcr.slug("watt-mistral-lora:12b-q4km-ctx8192") == "watt-mistral-lora-12b-q4km-ctx8192"
    assert mcr.slug("a/b:c") == "a-b-c"


def test_run_env_changes_only_model_and_blanks_role_models(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://host/v1")
    monkeypatch.setenv("LLM_COMPOSER_MODEL", "narrator")
    monkeypatch.setenv("LLM_TEMPERATURE", "0.7")
    env = mcr._run_env("tag-a")
    assert env["LLM_MODEL"] == "tag-a"
    assert env["LLM_BASE_URL"] == "http://host/v1"
    assert env["LLM_TEMPERATURE"] == "0"
    assert all(env[name] == "" for name in mcr.BLANK_ROLE_VARS)
