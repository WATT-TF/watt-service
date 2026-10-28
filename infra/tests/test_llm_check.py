"""infra/scripts/llm_check.py 테스트. 네트워크 없이 가짜 _request 로 본다."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "llm_check.py"
GPU = "http://gpu.invalid/v1"
NPU = "http://npu.invalid/v1"


@pytest.fixture()
def check(monkeypatch):
    spec = importlib.util.spec_from_file_location("llm_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["llm_check"] = module
    spec.loader.exec_module(module)
    for name in ("LLM_COMPOSER_MODEL", "EXT_LLM_REASONING_EFFORT", "LLM_API_KEY", "LLM_TEMPERATURE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_BASE_URL", GPU)
    monkeypatch.setenv("LLM_MODEL", "gpu-model")
    monkeypatch.setenv("LLM_REASONING_EFFORT", "none")
    monkeypatch.setenv("EXT_LLM_BASE_URL", NPU)
    monkeypatch.setenv("EXT_LLM_MODEL", "npu-model")
    return module


def _fake_servers(sent: list, npu_models=("npu-model",)):
    def fake(url, _api_key, payload=None):
        if url == "http://gpu.invalid/api/version":
            return {"version": "0.0"}
        if url.endswith("/api/version"):
            raise OSError("404")
        if url == f"{GPU}/models":
            return {"data": [{"id": "gpu-model"}]}
        if url == f"{NPU}/models":
            return {"data": [{"id": m} for m in npu_models]}
        sent.append((url, payload))
        return {"choices": [{"message": {"content": "2"}}]}

    return fake


def test_reasoning_effort_sent_only_to_ollama(check, monkeypatch, capsys):
    sent: list = []
    monkeypatch.setattr(check, "_request", _fake_servers(sent))
    assert check.main() == 0
    by_url = {url: payload for url, payload in sent}
    assert by_url[f"{GPU}/chat/completions"]["reasoning_effort"] == "none"
    assert "reasoning_effort" not in by_url[f"{NPU}/chat/completions"]
    out = capsys.readouterr().out
    assert "[Ollama]" in out and "Ollama 아님" in out


def test_explicit_ext_effort_still_not_sent_to_non_ollama(check, monkeypatch):
    monkeypatch.setenv("EXT_LLM_REASONING_EFFORT", "low")
    sent: list = []
    monkeypatch.setattr(check, "_request", _fake_servers(sent))
    assert check.main() == 0
    assert all("reasoning_effort" not in p for u, p in sent if u.startswith(NPU))


def test_missing_model_hint_is_server_neutral(check, monkeypatch, capsys):
    monkeypatch.setattr(check, "_request", _fake_servers([], npu_models=()))
    assert check.main() == 1
    err = capsys.readouterr().err
    assert "서버 모델 목록에 없음" in err and "ollama" not in err.lower()
