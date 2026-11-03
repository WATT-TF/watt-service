"""패러프레이즈 실행(`eval.paraphrase.runner`): 고정 계획기와 결과 직렬화."""

from __future__ import annotations

from watt_ai.eval.paraphrase.grade import Grade, from_answer
from watt_ai.eval.paraphrase.items import ParaItem
from watt_ai.eval.paraphrase.runner import FixedPlanner, ItemResult
from watt_ai.ext.finetune.templates import Call

CALLS = (Call("get_smp", {"start_date": "2025-01-01", "end_date": "2025-01-31"}),)


def test_fixed_planner_returns_same_llm_shaped_plan_on_replan():
    planner = FixedPlanner(CALLS)
    first, again = planner.plan("q"), planner.plan("q", feedback=())
    assert first == again and first.source == "llm"
    assert [(c.tool, dict(c.args)) for c in first.calls] == [("get_smp", dict(CALLS[0].arguments))]
    assert first.calls[0].purpose is None  # LLM 계획과 같이 목적을 붙이지 않는다


def test_item_result_row_has_expected_and_actual_plan():
    item = ParaItem("PP-0001", "q", "get_smp", "t", ("template",), (CALLS,))
    trace = {"plan_source": "rules", "fallback_reason": "connection", "plans": [{"calls": [
        {"tool": "get_smp", "arguments": {"start_date": "2025-01-01"}, "ok": True}]}]}  # fmt: skip
    outcome = from_answer({"status": "answered", "figures": []}, trace, 12)
    row = ItemResult(item, outcome, Grade(False, "figures", True), (outcome,)).to_dict()
    assert row["calls"] == [{"tool": "get_smp", "arguments": {"start_date": "2025-01-01"}}]
    assert row["expected_calls"][0][0]["tool"] == "get_smp"
    assert (row["fallback_reason"], row["latency_ms"], row["expected_status"]) == ("connection", 12, ["answered"])
