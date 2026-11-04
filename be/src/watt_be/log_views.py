"""검증로그 응답 모양(L1·L2·L3). 입출력 없는 순수 함수만 둔다.

값이 없으면 0 이 아니라 null 이다(명세 1-3): 질의가 0건인 기간의 비율·평균은 null.
L3 의 attempts·timing_ms·tool_calls 는 ai 로그 레코드(X06, run_log)가 들어오면 채우고, 없으면 null(FE 가 그 표를 숨김).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .basis import question_scope
from .doc_builders import ref_status
from .logs import RESULTS, LogItem, LogRecord, ResultCount, result_of, retry_count
from .queries import STATE_BY_ERROR


def _pct(part: int, whole: int) -> float | None:
    return round(part * 100 / whole, 1) if whole else None


def _seconds(ms: float | None) -> float | None:
    return round(ms / 1000, 1) if ms is not None else None


def summary(counts: list[ResultCount]) -> dict[str, Any]:
    by = {c.result: c for c in counts}
    n = {r: by[r].count if r in by else 0 for r in RESULTS}
    total = sum(n.values())
    retry = by.get("retry_pass")
    elapsed_sum = sum(c.elapsed_avg_ms * c.count for c in counts if c.elapsed_avg_ms is not None)
    maxes = [c.elapsed_max_ms for c in counts if c.elapsed_max_ms is not None]
    return {
        "total": total,
        "pass_rate_pct": _pct(n["pass"] + n["retry_pass"], total),
        "first_pass": {"count": n["pass"], "pct": _pct(n["pass"], total)},
        "retry_pass": {
            "count": n["retry_pass"],
            "avg_retry": round(retry.retry_sum / retry.count, 2) if retry and retry.count else None,
        },
        "blocked": n["blocked"],
        "refused": n["refused"],
        "failed": n["failed"],
        "latency_s": {
            "avg": _seconds(elapsed_sum / total) if total else None,
            "max": _seconds(max(maxes, default=None)),
        },
    }


def list_item(item: LogItem) -> dict[str, Any]:
    return {
        "query_id": item.query_id,
        "at": item.created_at.isoformat(),
        "question": item.question,
        "user": {"name": item.user_name, "team": item.user_team},
        "model": item.model,
        "result": item.result,
        "latency_s": _seconds(item.elapsed_ms),
        "documents_count": item.documents_count,
        "status": item.answer_status,
        "answer_summary": item.answer_summary,
    }


def _from_run_log(run_log: Mapping[str, Any] | None, key: str) -> Any:
    return (run_log or {}).get(key)


def detail(rec: LogRecord, titles: Mapping[int, tuple[str, bool]]) -> dict[str, Any]:
    result = result_of(rec.error_code, rec.answer)
    blocked = STATE_BY_ERROR.get(rec.error_code or "") == "blocked"
    message = rec.error_message or ""
    return {
        "query_id": rec.query_id,
        "question": rec.question,
        "at": rec.created_at.isoformat(),
        "user": {"login_id": rec.user_login, "name": rec.user_name, "team": rec.user_team},
        "auth_method": rec.auth_method,
        "result": result,
        "scope": rec.scope,
        "references": [ref_status(r, titles) for r in rec.ref_docs or []],
        "env": {
            "model": rec.model,
            "ext_llm_model": rec.ext_llm_model,
            "prompt_version": rec.prompt_version,
            "latency_ms": rec.elapsed_ms,
            "retry_count": retry_count(rec.answer) if rec.answer is not None else None,
            "agent_question": _from_run_log(rec.run_log, "agent_question"),  # ai 에 넘긴 문장 그대로
        },
        "data_scope": question_scope(),
        "validation": rec.validation,
        "attempts": _from_run_log(rec.run_log, "attempts"),
        "timing_ms": _from_run_log(rec.run_log, "timing_ms"),
        "tool_calls": rec.tool_calls if rec.tool_calls is not None else _from_run_log(rec.run_log, "tool_calls"),
        "answer": rec.answer,
        "blocked": {"retry_count": None, "reason": message, "rule_errors": []} if blocked else None,
        "error": {"error_code": rec.error_code, "message": message} if rec.error_code and not blocked else None,
        "documents": rec.documents,
    }
