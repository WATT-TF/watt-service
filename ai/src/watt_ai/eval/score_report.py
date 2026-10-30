"""Aggregate per-question judgements into the spec 07 base metrics.

Scores keep three kinds apart: spec formulas (numeric accuracy, latency), internal
proportional assumptions (limit, refusal, schema), and manual review that is still
pending (evidence, refusal alternatives, figures whose meaning is unconfirmed).
Pending review is never counted as pass or as zero; scores that depend on it are
given as a range [confirmed, upper].
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

from .score_input import Expected, Run, canonical
from .score_items import FAIL, PASS, REVIEW, judge_item
from .score_spans import DataSpans, describe


def _line(confirmed: int, upper: int, total: int, line: float) -> bool | None:
    """합격선 충족: True, 미충족: False, 수동 확인 결과에 달림: None."""
    if not total:
        return None
    if confirmed / total >= line - 1e-9:
        return True
    return None if upper / total >= line - 1e-9 else False


def _score(basis: str, confirmed: int, upper: int, total: int, points: int) -> dict[str, Any]:
    """[확정 하한, 수동 확인이 모두 통과일 때 상한]. 대상이 없으면 None."""
    return {"basis": basis, "range": [confirmed / total * points, upper / total * points] if total else None}


def _verdicts(rows: list[dict[str, Any]]) -> dict[str, int]:
    return {verdict: sum(row["verdict"] == verdict for row in rows) for verdict in (PASS, REVIEW, FAIL)}


def metrics(expected: Expected, items: list[dict[str, Any]], policy: dict[str, Any]) -> dict[str, Any]:
    by_id = {item["query_id"]: item for item in items}
    points, lines = policy["points"], policy["pass_lines"]

    numeric = [item["numeric"] for item in items if item["numeric"] is not None]
    n = _verdicts(numeric)
    total = len(numeric)
    numeric_metric = {
        "total": total,
        **n,
        "pass_line_met": _line(n[PASS], n[PASS] + n[REVIEW], total, lines["numeric"]),
        "score": _score("spec", n[PASS], n[PASS] + n[REVIEW], total, points["numeric"]),
    }

    limit = [by_id[e["query_id"]]["limit"] for e in expected.items if e["caveats_required"]]
    passed = sum(row["verdict"] == PASS for row in limit)
    limit_metric = {
        "total": len(limit),
        PASS: passed,
        FAIL: len(limit) - passed,
        "pass_line_met": _line(passed, passed, len(limit), lines["limit"]),
        "score": _score("internal_proportional", passed, passed, len(limit), points["limit"]),
    }

    refusal = [item["refusal"] for item in items if item["refusal"] is not None]
    r = _verdicts(refusal)
    over = [i["query_id"] for i in items if i["expected_status"] != "refused" and i["actual_status"] == "refused"]
    refusal_metric = {
        "total": len(refusal),
        "auto_ok_manual_pending": r[REVIEW],
        FAIL: r[FAIL],
        "over_refusals": over,
        "pass_line_met": _line(0, r[REVIEW], len(refusal), lines["refusal"]),
        "score": _score("internal_proportional", 0, r[REVIEW], len(refusal), points["refusal"]),
    }

    schema = [item["schema"] for item in items]
    first, final = sum(row["first_pass"] for row in schema), sum(row["final_pass"] for row in schema)
    schema_metric = {
        "total": len(schema),
        "first_pass": first,
        "final_pass": final,
        "retry_count_recorded": sum(bool(row.get("retry_count_recorded")) for row in schema),
        "pass_line_met": _line(first, first, len(schema), lines["schema_first"]),
        "score": _score("internal_proportional", first, first, len(schema), points["schema"]),
    }

    latency = [item["latency"] for item in items]
    included = [row["ms"] for row in latency if row["included"]]
    mean = sum(included) / len(included) if included else None
    target_ms = policy["spec"]["latency_target_s"] * 1000
    met = None if mean is None else mean <= target_ms
    completed = sum(item["answer_state"] == "usable" for item in items)
    latency_metric = {
        "total": len(latency),
        "mean_ms": mean,
        "included": len(included),
        "excluded_no_result": len(latency) - len(included),
        "pass_line_met": met,
        "score": {"basis": "spec", "range": None if met is None else [points["latency"] * met] * 2},
        "aux": {
            "completed": completed,
            "failed": len(items) - completed,
            "penalty_mean_ms": sum(row["penalty_ms"] for row in latency) / len(latency) if latency else None,
        },
    }

    traces = [item["trace"] for item in items]
    auto_ok = sum(bool(trace and trace["auto_ok"]) for trace in traces)
    evidence_metric = {
        "total": len(traces),
        "auto_ok": auto_ok,
        "untraced_numbers": sum(len(trace["untraced"]) for trace in traces if trace),
        "bad_source_refs": sum(len(trace["bad_source_refs"]) for trace in traces if trace),
        "ref_mismatch": sum(len(trace["ref_mismatch"]) for trace in traces if trace),
        "ref_unverified": sum(len(trace["ref_unverified"]) for trace in traces if trace),
        "pass_line_met": None if auto_ok == len(traces) else False,
        "score": {"basis": "manual_pending", "range": None},
    }
    return {
        "numeric": numeric_metric,
        "evidence": evidence_metric,
        "limit": limit_metric,
        "refusal": refusal_metric,
        "schema": schema_metric,
        "latency": latency_metric,
    }


def _scores(m: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    # 근거 인용률(수동 채점)은 자동 소계에 넣지 않는다. 계산할 수 없는 점수는 0으로 더하고 지표에 None으로 남긴다
    parts = {
        key: m[key]["score"]["range"] or [0.0, 0.0] for key in ("numeric", "limit", "refusal", "schema", "latency")
    }
    points = policy["points"]
    return {
        "spec_formula": {key: parts[key] for key in ("numeric", "latency")},
        "internal_assumption": {key: parts[key] for key in ("limit", "refusal", "schema")},
        "auto_subtotal": [sum(low for low, _ in parts.values()), sum(high for _, high in parts.values())],
        "auto_subtotal_max": sum(points[key] for key in parts),
        "manual_pending_points": points["evidence"],
        "base_max_without_variants_and_reproducibility": sum(points.values()),
    }


def manual_review(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for item in items:
        numeric = item["numeric"] or {}
        for figure in numeric.get("figures", []):
            hit = figure.get("matched")
            if figure["required"] and hit and hit["meaning"] == "unknown":
                rows.append(
                    {
                        "query_id": item["query_id"],
                        "kind": "수치 의미 확인",
                        "detail": f"{figure['key']}: {hit['basis']}",
                    }
                )
        refusal = item["refusal"]
        if refusal and refusal["verdict"] == REVIEW:
            rows.append({"query_id": item["query_id"], "kind": "거부 대안 문장", "detail": refusal["summary"]})
        trace = item["trace"]
        if trace and not trace["auto_ok"]:
            detail = (
                f"추적 안 된 숫자 {trace['untraced']}, 잘못된 source_ref {trace['bad_source_refs']}, "
                f"참조 범위 충돌 {trace['ref_mismatch']}, 참조 조건 해석 불가 {trace['ref_unverified']}"
            )
            rows.append({"query_id": item["query_id"], "kind": "근거 추적", "detail": detail})
    return rows


def score_run(
    run: Run, expected: Expected, schema: dict[str, Any], policy: dict[str, Any], spans: DataSpans | None = None
) -> dict[str, Any]:
    items = [
        judge_item(e, run.items.get(e["query_id"]), schema, expected.tolerance, policy, spans) for e in expected.items
    ]
    m = metrics(expected, items, policy)
    report = run.report
    env = report.get("run_environment") if isinstance(report.get("run_environment"), dict) else {}
    return {
        "report": {
            "path": str(run.path),
            "file_sha256": run.file_sha256,
            "report_sha256": report.get("report_sha256"),
            "report_version": report.get("report_version"),
            "run_id": report.get("run_id"),
            "started_at": report.get("started_at"),
        },
        "environment": {
            "git_commit": env.get("git_commit"),
            "git_dirty": env.get("git_dirty"),
            "single_version": env.get("single_version"),
            "recorded_models": report.get("recorded_models"),
            "requested_llm_models": env.get("requested_llm_models"),
        },
        "checks": run.checks,
        "comparable": run.comparable,
        "issues": run.issues,
        "missing_items": run.missing,
        "metrics": m,
        "scores": _scores(m, policy),
        "manual_review": manual_review(items),
        "items": items,
    }


def build_result(
    expected: Expected,
    runs: list[Run],
    schema: dict[str, Any],
    schema_sha256: str,
    policy: dict[str, Any],
    spans: DataSpans | None = None,
) -> dict[str, Any]:
    return {
        "label": policy["label"],
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "policy": {"version": policy["version"], "sha256": hashlib.sha256(canonical(policy)).hexdigest(), **policy},
        "expected": {
            "path": str(expected.path),
            "sha256": expected.sha256,
            "spec_sha256": expected.data.get("spec_sha256"),
            "tolerance": expected.tolerance,
            "basis": expected.data.get("basis"),
        },
        "schema_sha256": schema_sha256,
        # 근거 추적의 데이터 기간 경계(DEC-20261028-04 보완 7). 없으면 경계 날짜는 추적하지 않았다
        "data_spans": describe(spans),
        "runs": [score_run(run, expected, schema, policy, spans) for run in runs],
    }
