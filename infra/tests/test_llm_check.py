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
    monkeypatch.setitem(sys.modules, "llm_check", module)
    spec.loader.exec_module(module)
    for name in ("LLM_COMPOSER_MODEL", "EXT_LLM_REASONING_EFFORT", "EXT_LLM_API_KEY", "LLM_TEMPERATURE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_BASE_URL", GPU)
    monkeypatch.setenv("LLM_MODEL", "gpu-model")
    monkeypatch.setenv("LLM_API_KEY", "grading-key")
    monkeypatch.setenv("LLM_REASONING_EFFORT", "none")
    monkeypatch.setenv("EXT_LLM_BASE_URL", NPU)
    monkeypatch.setenv("EXT_LLM_MODEL", "npu-model")
    return module


def _fake_servers(sent: list, npu_models=("npu-model",), message=None):
    """sent에 (url, 키, payload, timeout)을 남긴다."""

    def fake(url, api_key, payload=None, timeout=300):
        sent.append((url, api_key, payload, timeout))
        if url == "http://gpu.invalid/api/version":
            return {"version": "0.0"}
        if url.endswith("/api/version"):
            raise OSError("404")
        if url == f"{GPU}/models":
            return {"data": [{"id": "gpu-model"}]}
        if url == f"{NPU}/models":
            return {"data": [{"id": m} for m in npu_models]}
        return {"choices": [{"message": message or {"content": "2"}}]}

    return fake


def _chats(sent: list) -> dict:
    return {url: payload for url, _key, payload, _t in sent if url.endswith("/chat/completions")}


def test_reasoning_effort_sent_only_to_ollama(check, monkeypatch, capsys):
    sent: list = []
    monkeypatch.setattr(check, "_request", _fake_servers(sent))
    assert check.main() == 0
    chats = _chats(sent)
    assert chats[f"{GPU}/chat/completions"]["reasoning_effort"] == "none"
    assert "reasoning_effort" not in chats[f"{NPU}/chat/completions"]
    captured = capsys.readouterr()
    assert "[Ollama]" in captured.out and "Ollama 아님" in captured.out
    assert "reasoning_effort=none: Ollama 서버가 아니라 보내지 않음" in captured.err


def test_explicit_ext_effort_dropped_with_warning(check, monkeypatch, capsys):
    monkeypatch.setenv("EXT_LLM_REASONING_EFFORT", "low")
    sent: list = []
    monkeypatch.setattr(check, "_request", _fake_servers(sent))
    assert check.main() == 0
    assert "reasoning_effort" not in _chats(sent)[f"{NPU}/chat/completions"]
    assert "reasoning_effort=low" in capsys.readouterr().err


def test_grading_key_not_sent_to_ext_host(check, monkeypatch):
    sent: list = []
    monkeypatch.setattr(check, "_request", _fake_servers(sent))
    assert check.main() == 0
    assert {key for url, key, _p, _t in sent if url.startswith("http://npu.invalid")} == {""}
    assert {key for url, key, _p, _t in sent if url.startswith("http://gpu.invalid")} == {"grading-key"}

    monkeypatch.setenv("EXT_LLM_API_KEY", "ext-key")
    sent.clear()
    assert check.main() == 0
    assert {key for url, key, _p, _t in sent if url.startswith("http://npu.invalid")} == {"ext-key"}


def test_ext_inherits_grading_key_when_same_server(check, monkeypatch):
    monkeypatch.delenv("EXT_LLM_BASE_URL")
    monkeypatch.setenv("EXT_LLM_MODEL", "gpu-model")
    monkeypatch.setenv("EXT_LLM_API_KEY", "ignored")
    targets = check._targets()
    assert {t[4] for t in targets} == {"grading-key"}


def test_probe_uses_short_timeout(check, monkeypatch):
    sent: list = []
    monkeypatch.setattr(check, "_request", _fake_servers(sent))
    assert check.main() == 0
    probes = [t for url, _k, _p, t in sent if url.endswith("/api/version")]
    assert probes and all(t == check.PROBE_TIMEOUT_S for t in probes)


def test_counts_reasoning_content(check, monkeypatch, capsys):
    message = {"content": "2", "reasoning_content": "생각" * 5}
    monkeypatch.setattr(check, "_request", _fake_servers([], message=message))
    assert check.main() == 0
    assert "thinking 10자" in capsys.readouterr().out


def test_missing_model_hint_is_server_neutral(check, monkeypatch, capsys):
    monkeypatch.setattr(check, "_request", _fake_servers([], npu_models=()))
    assert check.main() == 1
    err = capsys.readouterr().err
    assert "서버 모델 목록에 없음" in err and "ollama" not in err.lower()
