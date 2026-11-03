"""개발용 실행: 질문을 `core.pipeline.run` + 확장 계획기로 돌리고, 문항별 진단 기록과 리포트를 만든다.

진단 기록은 P2-I03 ②③ 판단용이다. ②는 응답 형식(`source`: tool_calls·content·none·invalid),
③은 status·도구 선택(같은 질문의 core 리포트와 `compare`). 답 JSON 파일 계약(run_batch)은 따르지 않는다.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from watt_ai.core.composer import Composer
from watt_ai.core.pipeline import PipelineError, run
from watt_data.query import registry
from watt_data.query.frames import Frames

from ..config import ExtLLMSettings
from .client import LLMError, OpenAIChatClient
from .planner import ExtLLMPlanner
from .prompt import PROMPT_VERSION, prompt_version, system_prompt

REPORT_KIND = "ext-devcore-v1"


def build_planner(frames: Frames, settings: ExtLLMSettings, version: str | None = None) -> ExtLLMPlanner:
    """version 이 없으면 EXT_PLAN_PROMPT_VERSION(기본 plan_v2). 파인튜닝 모델의 학습 판과 같아야 한다."""
    version = version or prompt_version()
    return ExtLLMPlanner(
        OpenAIChatClient(settings), system_prompt(frames, version), registry.declarations(), prompt_version=version
    )


def _reply_record(reply: Any) -> dict[str, Any]:
    return {
        "source": reply.source,
        "latency_ms": int(reply.latency_s * 1000),
        "reasoning_chars": reply.reasoning_chars,
        "calls": [{"tool": c.name, "args": dict(c.arguments)} for c in reply.calls],
        "content": reply.content[:300] if not reply.calls else "",
        "error": reply.error,
    }


def ask(
    query_id: str, question: str, planner: ExtLLMPlanner, frames: Frames, composer: Composer | None = None
) -> dict[str, Any]:
    """한 문항. 실패해도 예외 대신 `error_code`가 있는 기록을 돌려준다. `composer`: 답 요약 서술기(없으면 템플릿)."""
    started = time.perf_counter()
    item: dict[str, Any] = {"query_id": query_id, "status": None, "error_code": None, "error": None}
    try:
        result = run(query_id, question, planner, frames, composer=composer)
        item |= {"status": result.answer["status"], "replans": result.replans, "answer": result.answer}
        item["trace"] = result.trace.to_dict()  # 실행된 도구 호출(백엔드 검증로그가 쓴다)
        item["tool_errors"] = [
            {"attempt": n, "tool": e.call.tool, "error": e.result.to_dict()}
            for n, attempt in enumerate(result.attempts)
            for e in attempt.executed
            if not e.ok
        ]
    except PipelineError as error:
        item |= {"error_code": error.code, "error": str(error), "trace": error.trace.to_dict()}
    except LLMError as error:
        item |= {"error_code": "llm_error", "error": str(error)}
    except Exception as error:  # 개발용: 한 문항 실패로 전체 실행을 멈추지 않는다
        item |= {"error_code": "other_error", "error": f"{type(error).__name__}: {error}"}
    item["latency_ms"] = int((time.perf_counter() - started) * 1000)
    item["attempts"] = [_reply_record(reply) for reply in planner.replies]
    return item


def run_all(
    records: Iterable[Mapping[str, Any]],
    planner: ExtLLMPlanner,
    frames: Frames,
    progress: Callable[[int, str], None] | None = None,
) -> list[dict[str, Any]]:
    items = []
    for n, record in enumerate(records, 1):
        items.append(ask(str(record["query_id"]), str(record["question"]), planner, frames))
        if progress:
            progress(n, items[-1]["status"] or items[-1]["error_code"])
    return items


def _endpoint(base_url: str) -> str:
    parts = urlsplit(base_url)
    return f"{parts.scheme}://{parts.hostname}{f':{parts.port}' if parts.port else ''}"


def build_report(
    items: list[dict[str, Any]], settings: ExtLLMSettings, commit: str | None, version: str = PROMPT_VERSION
) -> dict[str, Any]:
    latencies = [item["latency_ms"] for item in items]
    replies = [attempt for item in items for attempt in item["attempts"]]
    return {
        "kind": REPORT_KIND,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "commit": commit,
        "model": settings.model,
        "endpoint": _endpoint(settings.base_url),
        "temperature": settings.temperature,
        "extra_body_keys": sorted(settings.extra_body),
        "prompt_version": version,
        "n": len(items),
        "counts": dict(Counter(item["status"] or item["error_code"] for item in items)),
        "reply_sources": dict(Counter(reply["source"] for reply in replies)),
        "max_reasoning_chars": max((reply["reasoning_chars"] for reply in replies), default=0),
        "latency_ms": {"mean": int(sum(latencies) / len(latencies)) if items else 0, "max": max(latencies, default=0)},
        "items": items,
    }


def _outcome(item: Mapping[str, Any]) -> str:
    return str(item.get("status") or item.get("error_code") or "-")


def _tools(item: Mapping[str, Any]) -> str:
    """dev 리포트는 마지막 시도의 호출. core(run_public) 리포트는 `plan`: 호출 목록이 있으면 이름,
    지금 규칙 해석기 형식(`metric`·`operation`)이면 그 둘."""
    if "attempts" in item:
        calls = item["attempts"][-1]["calls"] if item["attempts"] else []
        return ",".join(c["tool"] for c in calls) or "-"
    plan = item.get("plan") or {}
    calls = plan.get("calls") or plan.get("tool_calls") or []
    if calls:
        return ",".join(str(c.get("tool") or c.get("name")) for c in calls if isinstance(c, Mapping))
    return f"{plan['metric']}:{plan.get('operation')}" if plan.get("metric") else "-"


def compare_markdown(dev: Mapping[str, Any], base: Mapping[str, Any]) -> str:
    """기준 리포트(core `run_public` 또는 다른 dev 리포트)와 문항별 status·도구 비교."""
    base_items = {str(i["query_id"]): i for i in base.get("items", [])}
    rows = ["| 문항 | 기준 | dev | 같음 | 기준 도구 | dev 도구 | dev ms |", "|---|---|---|---|---|---|---|"]
    same = 0
    for item in dev["items"]:
        other = base_items.get(str(item["query_id"]), {})
        a, b = _outcome(other), _outcome(item)
        same += a == b
        mark = "O" if a == b else "X"
        rows.append(
            f"| {item['query_id']} | {a} | {b} | {mark} | {_tools(other)} | {_tools(item)} | {item['latency_ms']} |"
        )
    head = (
        f"status 같음 {same}/{len(dev['items'])} · dev 모델 `{dev.get('model')}` · 응답 형식 {dev.get('reply_sources')}"
    )
    return "\n".join([head, "", *rows]) + "\n"
