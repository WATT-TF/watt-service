"""외부 연결 점검(/api/health/deps). 시연 전 DB·확장 LLM이 닿는지 한 번에 본다.

확장 LLM은 GET {EXT_LLM_BASE_URL}/models 로 서버 응답과 모델 등록만 확인한다(생성 호출 없음).
생성까지 확인하려면 make llm-check.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from .history import HistoryStore
from .settings import ExtLLMSettings

TIMEOUT_S = 3


def check_db(store: HistoryStore | None) -> dict[str, Any]:
    if store is None:
        return {"status": "disabled", "detail": "WATT_APP_DB_PASSWORD 없음"}
    try:
        store.ping()
    except Exception as exc:  # noqa: BLE001 — 점검 결과로 돌려준다
        return {"status": "error", "detail": type(exc).__name__}
    return {"status": "ok"}


def check_ext_llm(ext: ExtLLMSettings) -> dict[str, Any]:
    result: dict[str, Any] = {"model": ext.model}
    if not (ext.base_url and ext.model):
        return result | {"status": "error", "detail": "EXT_LLM_BASE_URL·EXT_LLM_MODEL 필요"}
    req = urllib.request.Request(f"{ext.base_url}/models")
    if ext.api_key:
        req.add_header("Authorization", f"Bearer {ext.api_key}")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return result | {"status": "error", "detail": type(exc).__name__}
    served = {m.get("id") for m in body.get("data", []) if isinstance(m, dict)}
    if ext.model not in served:
        return result | {"status": "error", "detail": "서버에 모델이 없음"}
    return result | {"status": "ok"}
