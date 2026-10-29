"""기능 조합 커버리지: 홀드아웃 템플릿의 호출 모양·feature가 학습에 있는지."""

from watt_ai.ext.finetune.coverage import check_coverage, signature
from watt_ai.ext.finetune.generate import Sample
from watt_ai.ext.finetune.templates import Call, Template


def _template(template_id, feature=""):
    return Template(template_id, "g", lambda s: ("", []), feature=feature)


def _sample(template_id, split, *calls):
    return Sample("q", tuple(calls), template_id, "g", split, ("template",) if split == "eval" else ())


RANK = Call("get_daily_ranking", {"metric": "발전량", "n": 3})
RANK_COND = Call("get_daily_ranking", {"metric": "발전량", "n": 3, "condition_metric": "강수량"})


def test_signature_is_tool_and_sorted_argument_names_only():
    assert signature(_sample("a", "train", RANK_COND, Call("list_facilities", {}))) == (
        "get_daily_ranking(condition_metric,metric,n) + list_facilities()"
    )
    other_values = Call("get_daily_ranking", {"n": 7, "metric": "SMP"})
    assert signature(_sample("a", "train", RANK)) == signature(_sample("b", "train", other_values))


def test_holdout_shape_missing_from_train_is_reported():
    templates = {"plain": _template("plain"), "cond": _template("cond")}
    train = [_sample("plain", "train", RANK)]
    eval_samples = [_sample("cond", "eval", RANK_COND)]
    report = check_coverage(train, eval_samples, frozenset({"cond"}), templates)
    assert report["passed"] is False and report["uncovered"] == ["cond"]
    assert report["templates"]["cond"]["call_shapes"] == {signature(eval_samples[0]): 0}


def test_feature_must_also_appear_in_train_even_when_shape_is_covered():
    templates = {"avg": _template("avg"), "peak": _template("peak", "smp_extreme_day")}
    smp = Call("get_smp", {"kind": "최대"})
    report = check_coverage(
        [_sample("avg", "train", smp)], [_sample("peak", "eval", smp)], frozenset({"peak"}), templates
    )
    assert report["uncovered"] == ["peak"] and report["templates"]["peak"]["feature"] == {"smp_extreme_day": 0}

    templates["peak_train"] = _template("peak_train", "smp_extreme_day")
    train = [_sample("avg", "train", smp), _sample("peak_train", "train", smp)]
    report = check_coverage(train, [_sample("peak", "eval", smp)], frozenset({"peak"}), templates)
    assert report["passed"] is True and report["templates"]["peak"]["covered"] is True


def test_intentionally_uncovered_templates_pass_but_stay_listed():
    templates = {"plain": _template("plain"), "cond": _template("cond")}
    train = [_sample("plain", "train", RANK)]
    eval_samples = [_sample("cond", "eval", RANK_COND)]
    report = check_coverage(train, eval_samples, frozenset({"cond"}), templates, exempt={"cond": "일반화 확인용"})
    assert report["passed"] is True and report["uncovered"] == []
    assert report["intentionally_uncovered"] == {"cond": "일반화 확인용"}
    assert report["templates"]["cond"]["covered"] is False
