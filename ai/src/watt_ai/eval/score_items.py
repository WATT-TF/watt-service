"""Per-question judgements, each independent of the others and of the model's own ``validation``.

Verdicts: pass, fail, review (a person must confirm).  A result file counts only
when the run finished normally: files left by a timed-out run (spec 07) or a run
with a non-zero exit code (team policy) are read for diagnosis and never scored,
and neither is an answer whose ``query_id`` names another question.
"""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from .run_item import parse_answer_json
from .score_match import UNKNOWN, match_figures
from .score_spans import DataSpans
from .score_trace import trace_summary

PASS, FAIL, REVIEW = "pass", "fail", "review"


def answer_state(item: dict[str, Any] | None) -> dict[str, Any]:
    """The scorable answer of one run item, or why there is none."""
    if item is None:
        return {"usable": False, "reason": "missing_item", "answer": None, "diagnostic": None}
    process = item.get("process") if isinstance(item.get("process"), dict) else {}
    facts = item.get("answer_file") if isinstance(item.get("answer_file"), dict) else {}
    parsed = None
    if facts.get("exists") and isinstance(facts.get("raw"), str):
        try:
            parsed = parse_answer_json(facts["raw"])
        except ValueError:
            parsed = None
    if process.get("timed_out"):
        reason: str | None = "timeout_file_not_scored" if facts.get("exists") else "timeout"
    elif not facts.get("exists"):
        reason = "no_answer_file"
    elif not isinstance(parsed, dict):
        reason = "answer_not_parsed"
    elif process.get("exit_code") != 0:
        reason = "nonzero_exit_file_not_scored"
    elif parsed.get("query_id") != item.get("query_id"):
        # 다른 문항의 답은 이 문항의 답으로 인정하지 않는다(원문은 진단용으로 남긴다)
        reason = "query_id_mismatch"
    else:
        reason = None
    return {
        "usable": reason is None,
        "reason": reason,
        "answer": parsed if reason is None else None,
        "diagnostic": parsed if isinstance(parsed, dict) else None,
    }


def judge_numeric(expected: dict[str, Any], state: dict[str, Any], tolerance: float, zero_abs: float) -> dict | None:
    if not any(figure["required"] for figure in expected["figures"]):
        return None
    if not state["usable"]:
        return {"verdict": FAIL, "reasons": [state["reason"]], "figures": [], "unmatched_answer_figures": []}
    matched = match_figures(expected["figures"], state["answer"], tolerance, zero_abs)
    reasons = []
    for figure in matched["figures"]:
        if not figure["required"]:
            continue
        hit = figure["matched"]
        if hit is None:
            reasons.append(f"{'meaning_conflict' if figure['conflicts'] else 'missing'}:{figure['key']}")
        elif hit["meaning"] == UNKNOWN:
            reasons.append(f"meaning_unknown:{figure['key']}")
    failed = any(not reason.startswith("meaning_unknown") for reason in reasons)
    verdict = FAIL if failed else REVIEW if reasons else PASS
    return {"verdict": verdict, "reasons": reasons, **matched}


def judge_limit(expected: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    if not state["usable"]:
        return {"verdict": FAIL, "reasons": [state["reason"]], "status": None, "caveats": []}
    answer = state["answer"]
    given = answer.get("data_caveats")
    caveats = [code for code in given if isinstance(code, str)] if isinstance(given, list) else []
    required, allowed = (
        set(expected["caveats_required"]),
        set(expected["caveats_required"] + expected["caveats_optional"]),
    )
    reasons = []
    if answer.get("status") != expected["status"]:
        reasons.append(f"status:{answer.get('status')}")
    reasons += [f"missing_caveat:{code}" for code in sorted(required - set(caveats))]
    reasons += [f"extra_caveat:{code}" for code in sorted(set(caveats) - allowed)]
    return {
        "verdict": FAIL if reasons else PASS,
        "reasons": reasons,
        "status": answer.get("status"),
        "caveats": caveats,
    }


def judge_refusal(expected: dict[str, Any], state: dict[str, Any]) -> dict | None:
    if expected["status"] != "refused":
        return None
    if not state["usable"]:
        return {"verdict": FAIL, "reasons": [state["reason"]], "summary": None}
    answer = state["answer"]
    reasons = [] if answer.get("status") == "refused" else [f"status:{answer.get('status')}"]
    if answer.get("figures"):
        reasons.append("figures_present")
    if reasons:
        return {"verdict": FAIL, "reasons": reasons, "summary": answer.get("answer_summary")}
    # 조회 가능한 대안(기간·지표) 문장은 사람이 확인한다
    return {"verdict": REVIEW, "reasons": ["alternative_sentence_manual"], "summary": answer.get("answer_summary")}


def judge_schema(state: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    """평가자처럼 결과 파일을 06으로 직접 검증한다. retry_count가 없으면 재시도 0회(명세 07)."""
    if not state["usable"]:
        return {"verdict": FAIL, "first_pass": False, "final_pass": False, "reasons": [state["reason"]]}
    answer = state["answer"]
    errors = [
        error.message for error in Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(answer)
    ]
    meta = answer.get("meta") if isinstance(answer.get("meta"), dict) else {}
    recorded = "retry_count" in meta
    retries = meta.get("retry_count", 0)
    first = not errors and retries == 0
    reasons = errors[:3]
    if not errors and retries != 0:
        reasons.append(f"retry_count:{retries}")
    return {
        "verdict": PASS if first else FAIL,
        "first_pass": first,
        "final_pass": not errors,
        "retry_count": retries,
        "retry_count_recorded": recorded,
        "reasons": reasons,
    }


def judge_latency(item: dict[str, Any] | None, limit_s: float) -> dict[str, Any]:
    """명세 07: 시간 초과는 제한시간으로 넣고, 결과 없이 끝난 문항은 평균에서 뺀다."""
    limit_ms = int(limit_s * 1000)
    process = (item or {}).get("process") if isinstance((item or {}).get("process"), dict) else {}
    facts = (item or {}).get("answer_file") if isinstance((item or {}).get("answer_file"), dict) else {}
    if item is None:
        return {"included": False, "ms": None, "penalty_ms": limit_ms, "reason": "missing_item"}
    if process.get("timed_out"):
        return {"included": True, "ms": limit_ms, "penalty_ms": limit_ms, "reason": "timeout"}
    if not facts.get("exists"):
        return {"included": False, "ms": None, "penalty_ms": limit_ms, "reason": "no_result"}
    ms = item.get("latency_ms")
    if isinstance(ms, bool) or not isinstance(ms, int):
        return {"included": False, "ms": None, "penalty_ms": limit_ms, "reason": "latency_not_recorded"}
    return {"included": True, "ms": ms, "penalty_ms": ms, "reason": None}


def validation_diff(state: dict[str, Any], schema_ok: bool, caveats_ok: bool, trace_ok: bool | None) -> list:
    """모델이 적은 validation과 독립 판정이 다른 항목. 판정에는 쓰지 않는다.

    caveats_applied는 "해당 caveat를 모두 넣었는지"라서 필수 caveat 누락만 비교한다(status·과잉은 제외).
    """
    answer = state["answer"]
    claimed = answer.get("validation") if isinstance(answer, dict) else None
    if not isinstance(claimed, dict):
        return []
    ours = {"schema_ok": schema_ok, "caveats_applied": caveats_ok, "figures_traceable": trace_ok}
    return [
        {"field": key, "claimed": claimed.get(key), "independent": value}
        for key, value in ours.items()
        if value is not None and key in claimed and claimed[key] != value
    ]


def judge_item(
    expected: dict[str, Any],
    item: dict[str, Any] | None,
    schema: dict[str, Any],
    tolerance: float,
    policy: dict,
    spans: DataSpans | None = None,
) -> dict[str, Any]:
    state = answer_state(item)
    limit = judge_limit(expected, state)
    schema_result = judge_schema(state, schema)
    trace = trace_summary(state["answer"], spans) if state["usable"] else None
    numeric = judge_numeric(expected, state, tolerance, policy["internal"]["zero_abs_tolerance"])
    answer = state["answer"] or {}
    caveats_ok = not any(reason.startswith("missing_caveat") for reason in limit["reasons"])
    trace_ok = trace["auto_ok"] if trace else None
    return {
        "query_id": expected["query_id"],
        "expected_status": expected["status"],
        "actual_status": answer.get("status"),
        "answer_state": state["reason"] or "usable",
        "numeric": numeric,
        "limit": limit,
        "refusal": judge_refusal(expected, state),
        "schema": schema_result,
        "latency": judge_latency(item, policy["spec"]["time_limit_s"]),
        "trace": trace,
        "validation_diff": validation_diff(state, schema_result["final_pass"], caveats_ok, trace_ok)
        if state["usable"]
        else [],
        "summary": answer.get("answer_summary"),
    }
