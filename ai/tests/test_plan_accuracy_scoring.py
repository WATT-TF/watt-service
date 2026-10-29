"""문항 채점·집계: 도구별·refuse 사유별·홀드아웃별 분해, 응답시간 p95, 정답 없는 문항."""

from watt_ai.eval.plan_accuracy.scoring import aggregate, score
from watt_ai.eval.plan_accuracy.types import EvalItem, Prediction
from watt_ai.eval.plan_accuracy.types import PlannedCall as C

GEN = C("get_generation", {"start_date": "2024-03", "end_date": "2024-03"})
SMP = C("get_smp", {"kind": "주간평균", "start_date": "2024-03", "end_date": "2024-03"})
R_ITEM = C("refuse", {"reason": "item_not_in_data"})
R_PERIOD = C("refuse", {"reason": "period_out_of_range"})


def item(i, expected, holdout=()):
    return EvalItem(i, "s", f"q{i}", expected, {"holdout": list(holdout)})


def pred(calls, latency=1.0, source="tool_calls"):
    return Prediction(tuple(calls), latency, source)


def test_sample_flags(pa_norm):
    exact = score(item(0, (GEN, SMP)), pred([SMP, GEN]), pa_norm)  # 순서 무관
    assert (exact.tool_match, exact.args_exact, exact.schema_valid) == (True, True, True)
    wrong_args = score(
        item(1, (GEN,)), pred([C("get_generation", {"start_date": "2024-04", "end_date": "2024-04"})]), pa_norm
    )
    assert (wrong_args.tool_match, wrong_args.args_exact) == (True, False)
    empty = score(item(2, (GEN,)), pred([], source="none"), pa_norm)
    assert (empty.tool_match, empty.schema_valid) == (False, False)
    public = score(item(3, None), pred([GEN]), pa_norm)
    assert (public.tool_match, public.args_exact, public.schema_valid) == (None, None, True)


def test_breakdowns(pa_norm):
    scores = [
        score(item(0, (GEN,), ["template"]), pred([GEN], 1.0), pa_norm),
        score(item(1, (SMP,), ["alias"]), pred([R_PERIOD], 2.0), pa_norm),  # 답할 질문을 거부(오탐)
        score(item(2, (R_ITEM,), ["template", "alias"]), pred([R_ITEM], 3.0), pa_norm),
        score(item(3, (R_PERIOD,), ["template"]), pred([R_ITEM], 4.0), pa_norm),  # 사유 틀림
        score(item(4, (R_PERIOD,)), pred([], 9.0, source="error"), pa_norm),  # 요청 오류: 응답시간에서 제외
    ]
    m = aggregate(scores)
    assert m["overall"]["n"] == 5 and m["overall"]["args_exact"] == 0.4 and m["overall"]["request_errors"] == 1
    assert m["by_tool"]["get_generation"]["args_exact"] == 1.0
    assert m["by_tool"]["get_smp"] == {"n": 1, "tool_match": 0.0, "args_exact": 0.0, "schema_valid": 1.0, "called": 0.0}
    item_r, period_r = m["by_refuse_reason"]["item_not_in_data"], m["by_refuse_reason"]["period_out_of_range"]
    assert (item_r["expected_n"], item_r["recall"], item_r["predicted_n"], item_r["precision"]) == (1, 1.0, 2, 0.5)
    assert (period_r["expected_n"], period_r["recall"], period_r["refused_any"]) == (2, 0.0, 0.5)
    assert m["by_refuse_reason"]["false_refusal"] == {"expected_n": 2, "rate": 0.5}
    assert set(m["by_holdout"]) == {"template", "alias", "template+alias", "none"}
    assert m["latency"] == {"n": 4, "mean_s": 2.5, "p50_s": 2.0, "p95_s": 4.0, "max_s": 4.0}


def test_strict_ignores_calls_recovered_from_content_lenient_counts_them(pa_norm):
    recovered = pred([GEN], source="content")
    strict = score(item(0, (GEN,)), recovered, pa_norm, "strict")
    lenient = score(item(0, (GEN,)), recovered, pa_norm, "lenient")
    assert (strict.calls, strict.args_exact, strict.schema_valid) == ((), False, False)
    assert (lenient.args_exact, lenient.schema_valid) == (True, True)


def test_alternative_plan_counts_as_correct(pa_norm, pa_hq):
    everything = C("list_facilities", {})
    narrowed = C("list_facilities", {"headquarters": pa_hq[0]})
    with_alt = EvalItem(0, "s", "q0", (everything,), {}, ((narrowed,),))
    for calls in ([everything], [narrowed]):
        s = score(with_alt, pred(calls), pa_norm)
        assert (s.tool_match, s.args_exact) == (True, True)
    other_hq = score(with_alt, pred([C("list_facilities", {"headquarters": pa_hq[1]})]), pa_norm)
    assert (other_hq.tool_match, other_hq.args_exact) == (True, False)
    without_alt = score(item(1, (everything,)), pred([narrowed]), pa_norm)
    assert without_alt.args_exact is False
