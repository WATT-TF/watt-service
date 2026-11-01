"""비교표 오류 분석 절: 혼동표·인자별 오류·미거부 문항, 오류 분석 필드가 없는 이전 run."""

import copy

from watt_ai.eval.plan_accuracy.report import compare_markdown
from watt_ai.eval.plan_accuracy.runner import run
from watt_ai.eval.plan_accuracy.types import EvalItem, Prediction
from watt_ai.eval.plan_accuracy.types import PlannedCall as C

SMP = C("get_smp", {"kind": "주간평균", "start_date": "2024-03", "end_date": "2024-03"})
WEATHER = C("get_weather", {"start_date": "2024-03", "end_date": "2024-03"})
R_PERIOD = C("refuse", {"reason": "period_out_of_range"})


class Fixed:
    def __init__(self, answers):
        self.answers = answers

    def plan(self, system, question, tools):
        return Prediction(self.answers[question], 0.1, "tool_calls")


def _run(pa_tools, pa_norm):
    items = [
        EvalItem(0, "s", "q0", (SMP,), {"holdout": []}),
        EvalItem(1, "s", "q1", (SMP,), {"holdout": []}),
        EvalItem(2, "s", "q2", (R_PERIOD,), {"holdout": []}),
    ]
    answers = {"q0": (WEATHER,), "q1": (C("get_smp", {**SMP.arguments, "kind": "최대"}),), "q2": (SMP,)}
    meta = {"label": "base", "model": "m", "dataset": {"name": "synthetic_eval"}, "seed": 1, "prompt_version": "p"}
    return run(items, Fixed(answers), pa_tools, pa_norm, meta=meta)


def test_error_analysis_sections(pa_tools, pa_norm):
    markdown = compare_markdown([_run(pa_tools, pa_norm)])
    for text in (
        "## 혼동표 (strict",
        "| `get_smp` | 2 | 50.0% | `get_smp` 1 · `get_weather` 1 |",
        "| `get_smp.kind` | 1 |",
        "## `period_out_of_range` 정답인데 거부하지 않은 문항 (strict)",
        "**base · synthetic_eval** 1건",
        "- #2 q2 → get_smp(kind=주간평균, start_date=2024-03, end_date=2024-03)",
    ):
        assert text in markdown, text


def test_runs_without_analysis_fields_ask_for_rescore(pa_tools, pa_norm):
    new = _run(pa_tools, pa_norm)
    old = copy.deepcopy(new)
    old["label"] = "old"
    metrics = old["metrics"]["strict"]
    del metrics["confusion"], metrics["by_argument"], metrics["by_refuse_reason"]["period_out_of_range"]["missed"]
    markdown = compare_markdown([old, new])
    assert markdown.count("`rescore`로 다시 채점") == 3
    assert "| `get_smp.kind` | 1 |" in markdown
