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


def test_confusion_argument_errors_and_missed_refusals(pa_norm):
    weather = C("get_weather", {"start_date": "2024-03", "end_date": "2024-03"})
    smp_kind = C("get_smp", {"kind": "최대", "start_date": "2024-03-01", "end_date": "2024-03-31"})
    smp_kind_period = C("get_smp", {"kind": "최대", "start_date": "2024-04", "end_date": "2024-04"})
    scores = [
        score(item(0, (SMP,)), pred([weather]), pa_norm),  # 도구 혼동
        score(item(1, (SMP,)), pred([smp_kind]), pa_norm),  # kind만 다름(기간은 표기 차이라 같음)
        score(item(2, (SMP,)), pred([smp_kind_period]), pa_norm),  # kind·기간 다름
        score(item(3, (SMP,)), pred([SMP]), pa_norm),
        score(item(4, (R_PERIOD,)), pred([GEN]), pa_norm),  # 거부해야 하는데 조회
        score(item(5, (R_PERIOD,)), pred([R_ITEM]), pa_norm),  # 다른 사유로 거부
        score(item(6, (R_PERIOD,)), pred([R_PERIOD]), pa_norm),
        score(item(7, (GEN,)), pred([], source="none"), pa_norm),
    ]
    assert scores[1].arg_mismatch == ("get_smp.kind",)
    assert scores[2].arg_mismatch == ("get_smp.end_date", "get_smp.kind", "get_smp.start_date")
    assert scores[0].arg_mismatch == () and scores[3].arg_mismatch == ()
    m = aggregate(scores)
    assert m["confusion"]["get_smp"] == {"get_smp": 3, "get_weather": 1}
    assert m["confusion"]["refuse:period_out_of_range"] == {
        "get_generation": 1,
        "refuse:item_not_in_data": 1,
        "refuse:period_out_of_range": 1,
    }
    assert m["confusion"]["get_generation"] == {"(호출 없음)": 1}
    assert m["by_argument"] == {
        "samples": 3,
        "counts": {"get_smp.kind": 2, "get_smp.end_date": 1, "get_smp.start_date": 1, "refuse.reason": 1},
    }
    assert m["by_refuse_reason"]["period_out_of_range"]["missed"] == [4, 5]
