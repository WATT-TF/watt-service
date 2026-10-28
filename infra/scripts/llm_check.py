"""make llm-check: 도커 밖 LLM 서버(OpenAI 호환 API: Ollama·furiosa-llm 등) 연결 확인.

컨테이너 안에서 실행해 host.docker.internal 경로까지 확인한다.
확인 대상(같은 주소·모델은 한 번만):
  채점  LLM_BASE_URL + LLM_MODEL, (설정했으면) LLM_COMPOSER_MODEL
  확장  EXT_LLM_BASE_URL + EXT_LLM_MODEL (비우면 LLM_*와 같음)
키: 채점은 LLM_API_KEY. 확장은 EXT_LLM_API_KEY이고, EXT_LLM_BASE_URL이 비었을 때(채점과 같은 서버)만
LLM_API_KEY를 물려받는다. 채점 키가 다른 호스트로 나가지 않게 하기 위해서다.
reasoning_effort는 LLM_REASONING_EFFORT(확장은 EXT_LLM_REASONING_EFFORT, 비우면 채점값)를
Ollama 서버에만 보낸다. 다른 서버(furiosa-llm 등)는 값이 있어도 보내지 않고 stderr에 경고를 남긴다.
서버 종류는 주소의 /v1을 뗀 루트에 GET /api/version이 응답하는지로 판별한다(Ollama 전용 API).
주소마다 GET /models, 모델마다 짧은 질문 1회. 첫 질문 시간에는 모델 적재 시간이 포함된다.
주소·모델명은 코드에 쓰지 않고 환경변수로만 받는다.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

REQUEST_ERRORS = (urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError)
PROBE_TIMEOUT_S = 5  # 서버 종류 판별. /models가 이미 응답한 서버라 길게 기다릴 이유가 없다


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _request(url: str, api_key: str, payload: dict | None = None, timeout: float = 300) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    req.add_header("Content-Type", "application/json")
    if api_key:
        req.add_header("Authorization", f"Bearer {api_key}")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _is_ollama(base_url: str, api_key: str) -> bool:
    root = base_url.removesuffix("/v1")
    try:
        return "version" in _request(f"{root}/api/version", api_key, timeout=PROBE_TIMEOUT_S)
    except REQUEST_ERRORS:
        return False


def _targets() -> list[tuple[str, str, str, str, str]]:
    """(이름, 주소, 모델, reasoning_effort, 키). 같은 조합은 한 번만."""
    base = _env("LLM_BASE_URL").rstrip("/")
    effort = _env("LLM_REASONING_EFFORT")
    key = _env("LLM_API_KEY")
    ext_url = _env("EXT_LLM_BASE_URL")
    ext_base = (ext_url or base).rstrip("/")
    ext_effort = _env("EXT_LLM_REASONING_EFFORT") or effort
    ext_key = _env("EXT_LLM_API_KEY") if ext_url else key
    candidates = [
        ("채점 LLM_MODEL", base, _env("LLM_MODEL"), effort, key),
        ("채점 LLM_COMPOSER_MODEL", base, _env("LLM_COMPOSER_MODEL"), effort, key),
        ("확장 EXT_LLM_MODEL", ext_base, _env("EXT_LLM_MODEL") or _env("LLM_MODEL"), ext_effort, ext_key),
    ]
    targets: list[tuple[str, str, str, str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for label, url, model, reasoning, api_key in candidates:
        if model and (url, model, reasoning) not in seen:
            seen.add((url, model, reasoning))
            targets.append((label, url, model, reasoning, api_key))
    return targets


def main() -> int:
    temperature = float(_env("LLM_TEMPERATURE") or 0)
    if not _env("LLM_BASE_URL"):
        print("LLM_CHECK_FAILED: LLM_BASE_URL이 비어 있습니다", file=sys.stderr)
        return 1
    if not _env("LLM_MODEL"):
        print("LLM_CHECK_FAILED: LLM_MODEL이 비어 있습니다(.env에 지정)", file=sys.stderr)
        return 1

    failed = False
    listed: dict[str, list[str]] = {}
    ollama: dict[str, bool] = {}
    for label, base_url, model, reasoning, api_key in _targets():
        if base_url not in listed:
            try:
                data = _request(f"{base_url}/models", api_key).get("data") or []  # 모델이 없으면 null
                listed[base_url] = [m.get("id") for m in data]
            except REQUEST_ERRORS as exc:
                print(f"LLM_CHECK_FAILED: 모델 목록 조회 실패 ({base_url}/models): {exc}", file=sys.stderr)
                return 1
            ollama[base_url] = _is_ollama(base_url, api_key)
            server = "Ollama" if ollama[base_url] else "OpenAI 호환(Ollama 아님)"
            print(f"models @ {base_url} [{server}]: {', '.join(listed[base_url]) or '(없음)'}")

        if model not in listed[base_url]:
            print(
                f"[{label}] {model}: 서버 모델 목록에 없음 (서버에 그 이름으로 모델을 올렸는지 확인)",
                file=sys.stderr,
            )
            failed = True
            continue
        if reasoning and not ollama[base_url]:
            # Ollama 밖 서버는 reasoning_effort를 모르거나 다르게 해석한다
            print(f"[{label}] reasoning_effort={reasoning}: Ollama 서버가 아니라 보내지 않음", file=sys.stderr)
            reasoning = ""
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": "1+1은? 숫자만 답하세요."}],
            "temperature": temperature,
        }
        if reasoning:
            payload["reasoning_effort"] = reasoning
        started = time.monotonic()
        try:
            message = _request(f"{base_url}/chat/completions", api_key, payload)["choices"][0]["message"]
        except REQUEST_ERRORS as exc:
            print(f"[{label}] {model}: 질문 실패: {exc}", file=sys.stderr)
            failed = True
            continue
        elapsed = time.monotonic() - started
        content = (message.get("content") or "").strip()
        thought = len(message.get("reasoning") or message.get("reasoning_content") or "")
        print(
            f"[{label}] {model} (reasoning_effort={reasoning or '보내지 않음'}): "
            f"{elapsed:.1f}s, 답 {content[:80]!r}, thinking {thought}자"
        )
        if not content:
            print(f"[{label}] {model}: 답 내용이 비어 있음", file=sys.stderr)
            failed = True

    if failed:
        print("LLM_CHECK_FAILED", file=sys.stderr)
        return 1
    print("LLM_CHECK_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
