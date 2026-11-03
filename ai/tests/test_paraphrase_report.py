"""패러프레이즈 리포트(`eval.paraphrase.report`): 유형별 통과율·예비 경로 비중·비교 표."""

from __future__ import annotations

from watt_ai.eval.paraphrase.report import build_report, compare_markdown, to_markdown


def _row(group: str, passed: bool, fallback: bool = False, reason: str = "ok") -> dict:
    return {
        "group": group,
        "holdout": ["template"],
        "passed": passed,
        "reason": reason if not passed else "ok",
        "fallback": fallback,
        "fallback_reason": "empty_plan" if fallback else None,
        "model": "m",
        "prompt_version": "plan_v1",
        "latency_ms": 100,
    }


ROWS = [_row("a", True), _row("a", False, True, "figures"), _row("b", True, True)]


def test_rates_by_group_and_overall():
    report = build_report(ROWS, {"eval_seed": 1})
    assert (report["by_group"]["a"]["pass_rate"], report["by_group"]["a"]["fallback_rate"]) == (0.5, 0.5)
    assert report["by_group"]["a"]["reasons"] == {"figures": 1}
    assert report["overall"]["passed"] == 2 and report["overall"]["fallback_reasons"] == {"empty_plan": 2}
    assert report["by_holdout"]["template"]["n"] == 3
    assert report["meta"]["recorded_models"] == ["m"]


def test_markdown_tables():
    report = build_report(ROWS, {"eval_seed": 1})
    assert "| a | 2 | 1 | 50.0% | 50.0% | figures 1 |" in to_markdown(report)
    other = build_report([_row("a", True)], {})
    table = compare_markdown([("before", report), ("after", other)])
    assert "| a | 50.0% (50.0%) | 100.0% (0.0%) |" in table
    assert "| b | 100.0% (100.0%) | - |" in table
