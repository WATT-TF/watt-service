"""합성 데이터 생성: 정답 검증, 템플릿·별칭 홀드아웃, 재현성, 거부 비율. 설비는 합성 표를 쓴다."""

from collections import Counter
from datetime import date

import pytest

from watt_ai.ext.finetune.generate import CallChecker, GenerationConfig, generate, plan_holdout
from watt_ai.ext.finetune.lexicon import check_lexicon
from watt_ai.ext.finetune.templates import TEMPLATES, Call
from watt_ai.ext.finetune.templates.extras import EXTRA_GROUPS
from watt_ai.ext.finetune.vocab import build_vocabulary, load_vocabulary
from watt_data.paths import find_data_dir
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo

SMALL = GenerationConfig(seed=7, train_size=600, eval_size=150, refuse_ratio=0.25)


@pytest.fixture(scope="module")
def vocab():
    tools = registry.declarations()
    hq_a, hq_b = next(t for t in tools if t["function"]["name"] == "list_facilities")["function"]["parameters"][
        "properties"
    ]["headquarters"]["enum"]
    infos = [
        FacilityInfo("AA-X01", "가람태양광#1", "가람 #1 태양광", hq_a, "지상형"),
        FacilityInfo("AA-X02", "가람 수상태양광", "", hq_a, "수상형"),
        FacilityInfo("AA-X05", "가람센터태양광", "", hq_a, "건물형"),
        FacilityInfo("BB-X01", "나래태양광", "나래 태양광", hq_b, "지상형"),
        FacilityInfo("BB-X02", "나래 태양광 #2 발전소", "나래 #2 태양광", hq_b, "지상형"),
    ]
    periods = {i.facility_id: (date(2023, 11, 1), date(2026, 8, 31)) for i in infos}
    periods["AA-X05"] = (date(2026, 4, 1), date(2026, 8, 31))  # 늦게 시작한 설비
    return build_vocabulary(infos, periods, tools)


@pytest.fixture(scope="module")
def result(vocab):
    return generate(vocab, SMALL)


def test_lexicon_matches_declared_enums(vocab):
    assert check_lexicon(vocab) == []


def test_every_call_is_canonical_and_schema_valid(vocab, result):
    checker = CallChecker(vocab)
    for sample in [*result.train, *result.eval]:
        for call in sample.calls:
            assert checker.canonical(call) == call  # 이미 선언 순서·검증을 거친 값


def test_query_periods_inside_and_refused_periods_outside(vocab, result):
    lo, hi = vocab.supported
    for sample in result.train:
        for call in sample.calls:
            if call.name == "refuse" and call.arguments["reason"] == "period_out_of_range":
                assert sample.group == "refuse"
            elif "start_date" in call.arguments:
                assert lo.isoformat()[:7] <= call.arguments["start_date"][:7] <= hi.isoformat()[:7]


def test_checker_rejects_out_of_range_and_unknown_arguments(vocab):
    checker = CallChecker(vocab)
    with pytest.raises(ValueError, match="제공 범위"):
        checker.canonical(Call("get_generation", {"start_date": "2027-01", "end_date": "2027-02"}))
    with pytest.raises(ValueError, match="선언에 없는 인자"):
        checker.canonical(Call("get_generation", {"start_date": "2024-01", "end_date": "2024-02", "x": 1}))


def test_train_never_uses_holdout_templates_or_aliases(result):
    plan = result.plan
    held = {alias for names in plan.eval_aliases.values() for alias in names}
    assert plan.eval_templates and held
    for sample in result.train:
        assert sample.template_id not in plan.eval_templates
        assert not any(alias in sample.question for alias in held if not _inside_train_alias(alias, plan))


def _inside_train_alias(alias, plan):
    """홀드아웃 별칭이 학습 별칭의 일부 문자열이면(예: 공백 유무만 다름) 문장 포함 검사에서 뺀다."""
    return any(alias in other for names in plan.train_aliases.values() for other in names if other != alias)


def test_every_eval_sample_uses_a_holdout_element(result):
    assert all(sample.holdout for sample in result.eval)
    reasons = Counter(r for s in result.eval for r in s.holdout)
    assert reasons["template"] > 0 and reasons["alias"] > 0


def test_questions_are_unique_across_splits(result):
    questions = [s.question for s in [*result.train, *result.eval]]
    assert len(questions) == len(set(questions))


def test_same_seed_same_output(vocab, result):
    again = generate(vocab, SMALL)
    assert [(s.question, s.calls) for s in again.train] == [(s.question, s.calls) for s in result.train]
    assert [(s.question, s.calls) for s in again.eval] == [(s.question, s.calls) for s in result.eval]


def test_refuse_ratio_is_an_option(vocab):
    low = generate(vocab, GenerationConfig(seed=1, train_size=400, eval_size=80, refuse_ratio=0.1))
    high = generate(vocab, GenerationConfig(seed=1, train_size=400, eval_size=80, refuse_ratio=0.4))
    share = lambda samples: sum(s.group == "refuse" for s in samples) / len(samples)
    assert share(low.train) < 0.2 < share(high.train)
    assert share(low.eval) < 0.25 < share(high.eval)


def test_both_refuse_reasons_have_a_holdout_template(vocab):
    plan = plan_holdout(vocab, TEMPLATES, SMALL)
    strata = {TEMPLATES[t].holdout_group for t in plan.eval_templates}
    assert {"refuse:item_not_in_data", "refuse:period_out_of_range"} <= strata


def test_all_ten_tools_appear_as_answers(result):
    names = {c.name for s in result.train for c in s.calls}
    assert names == set(registry.tool_names())


def test_late_start_facility_is_queried_not_refused(result):
    late = [s for s in result.train if any("AA-X05" in c.arguments.get("facility_ids", []) for c in s.calls)]
    assert late and all(c.name != "refuse" for s in late for c in s.calls)


def test_reject_drops_candidates(vocab):
    blocked = generate(vocab, GenerationConfig(seed=3, train_size=100, eval_size=20), reject=lambda q: "합계" in q)
    assert blocked.rejected_public > 0
    assert all("합계" not in s.question for s in [*blocked.train, *blocked.eval])


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_real_vocabulary_generates_with_lexicon_in_sync():
    real = load_vocabulary()
    assert check_lexicon(real) == []
    generated = generate(real, GenerationConfig(seed=11, train_size=300, eval_size=60))
    assert len(generated.train) == 300 and len(generated.eval) == 60


def test_checker_validates_facility_names_like_the_tool(vocab):
    checker = CallChecker(vocab)
    hq = vocab.headquarters[0]
    for value in (["AA-X01"], [hq], ["수상형"], ["가람 #1 태양광"]):
        checker.canonical(
            Call("get_generation", {"start_date": "2024-01", "end_date": "2024-01", "facility_ids": value})
        )
    with pytest.raises(ValueError, match="알 수 없는"):
        checker.canonical(
            Call("get_generation", {"start_date": "2024-01", "end_date": "2024-01", "facility_ids": ["없는설비"]})
        )


def test_partial_overlap_is_off_by_default_and_straddles_when_on(vocab, result):
    assert all(s.group != "partial_overlap" for s in [*result.train, *result.eval])
    on = generate(vocab, GenerationConfig(seed=5, train_size=400, eval_size=80, include_partial_overlap=True))
    partial = [s for s in on.train if s.group == "partial_overlap"]
    assert partial
    lo, hi = vocab.supported
    for sample in partial:
        (call,) = sample.calls
        start, end = call.arguments["start_date"], call.arguments["end_date"]
        assert start < lo.isoformat()[:7] <= end or start <= hi.isoformat()[:7] < end


def test_checker_partial_mode_rejects_fully_inside_or_outside(vocab):
    checker = CallChecker(vocab)
    inside = Call("get_smp", {"kind": "주간평균", "start_date": "2024-01", "end_date": "2024-02"})
    outside = Call("get_smp", {"kind": "주간평균", "start_date": "2027-01", "end_date": "2027-02"})
    for call in (inside, outside):
        with pytest.raises(ValueError):
            checker.canonical(call, allow_partial=True)
    checker.canonical(
        Call("get_smp", {"kind": "주간평균", "start_date": "2026-07", "end_date": "2026-10"}), allow_partial=True
    )


def test_single_facility_list_also_accepts_its_headquarters(vocab, result):
    """설비 하나 정보 질문: 학습 목표는 전체 목록, 그 설비 본부로 좁힌 목록도 평가에서 인정한다."""
    hq_of = {f.facility_id: f.headquarters for f in vocab.facilities}
    single = ("lf_since", "lf_one_profile")
    samples = [s for s in [*result.train, *result.eval] if s.template_id in single]
    assert {s.template_id for s in samples} == set(single)
    for sample in samples:
        assert sample.calls == (Call("list_facilities", {}),)
        ((alternative,),) = sample.alternatives
        assert alternative.name == "list_facilities"
        assert alternative.arguments["headquarters"] in hq_of.values()
    others = [s for s in [*result.train, *result.eval] if s.template_id not in single]
    assert all(s.alternatives == () for s in others)


def test_train_only_templates_change_neither_holdout_nor_eval(vocab, result):
    """학습 전용 템플릿을 더해도 홀드아웃 선택·평가 샘플이 그대로다(빼고 만든 결과와 같다)."""
    without = {tid: t for tid, t in TEMPLATES.items() if not t.train_only}
    assert len(without) < len(TEMPLATES)
    base = generate(vocab, SMALL, templates=without)
    assert base.plan == result.plan
    assert [(s.question, s.calls) for s in base.eval] == [(s.question, s.calls) for s in result.eval]
    train_only = {tid for tid, t in TEMPLATES.items() if t.train_only}
    assert not train_only & result.plan.eval_templates
    assert not any(s.template_id in train_only for s in result.eval)
    drawn = {
        tid for tid in train_only if TEMPLATES[tid].group not in EXTRA_GROUPS
    }  # 추가 템플릿은 compose가 따로 뽑는다
    assert drawn <= {s.template_id for s in result.train}
    assert not {s.template_id for s in result.train} & (train_only - drawn)


def test_eval_seed_redraws_only_the_evaluation_sentences(vocab, result):
    """eval_seed는 평가 문장 추출만 바꾼다: 홀드아웃 선택·학습 샘플은 그대로, 기본값(0)은 기존 결과와 같다."""
    from dataclasses import replace

    same = generate(vocab, replace(SMALL, eval_seed=0))
    assert [(s.question, s.calls) for s in same.eval] == [(s.question, s.calls) for s in result.eval]
    other = generate(vocab, replace(SMALL, eval_seed=99))
    assert other.plan == result.plan  # 홀드아웃 템플릿·별칭이 같아 학습한 문구가 평가에 섞이지 않는다
    assert [(s.question, s.calls) for s in other.train] == [(s.question, s.calls) for s in result.train]
    assert {s.question for s in other.eval} != {s.question for s in result.eval}
    assert all(s.template_id in other.plan.eval_templates or "alias" in s.holdout for s in other.eval)
    assert not {s.question for s in other.eval} & {s.question for s in other.train}
