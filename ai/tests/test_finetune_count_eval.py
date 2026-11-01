"""개수 표현 학습 변형과 평가 세트: 정답 라벨, 기본 평가 불변, 홀드아웃·누출 분리."""

import re
from dataclasses import replace
from datetime import date

import pytest

from watt_ai.ext.finetune.count_eval import SPLIT, count_summary, generate_count_eval
from watt_ai.ext.finetune.counts import count_sets
from watt_ai.ext.finetune.dataset import to_record
from watt_ai.ext.finetune.generate import GenerationConfig, generate
from watt_ai.ext.finetune.templates import TEMPLATES
from watt_ai.ext.finetune.templates.counted import COUNT_GROUP, COUNT_ROLES
from watt_ai.ext.finetune.vocab import build_vocabulary
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo, expand_facilities

CONFIG = GenerationConfig(seed=7, train_size=600, eval_size=150, refuse_ratio=0.25, eval_count_size=80)


@pytest.fixture(scope="module")
def vocab():
    tools = registry.declarations()
    hq_a, hq_b = next(t for t in tools if t["function"]["name"] == "list_facilities")["function"]["parameters"][
        "properties"
    ]["headquarters"]["enum"][:2]
    infos = [
        FacilityInfo("AA-X01", "가람태양광#1", "가람 #1 태양광", hq_a, "지상형"),
        FacilityInfo("AA-X02", "가람 수상태양광", "가람 수상태양광", hq_a, "수상형"),
        FacilityInfo("AA-X05", "가람센터태양광", "", hq_a, "건물형"),
        FacilityInfo("BB-X01", "나래태양광", "나래 태양광", hq_b, "지상형"),
        FacilityInfo("BB-X02", "나래 태양광 #2 발전소", "나래 #2 태양광", hq_b, "지상형"),
    ]
    periods = {i.facility_id: (date(2023, 11, 1), date(2026, 8, 31)) for i in infos}
    periods["AA-X05"] = (date(2026, 4, 1), date(2026, 8, 31))
    return build_vocabulary(infos, periods, tools)


@pytest.fixture(scope="module")
def result(vocab):
    return generate(vocab, CONFIG)


@pytest.fixture(scope="module")
def counted_eval(vocab, result):
    existing = {s.question for s in [*result.train, *result.eval]}
    samples, rejected = generate_count_eval(vocab, CONFIG, TEMPLATES, existing)
    return samples, rejected, existing


def test_default_eval_is_unchanged_by_count_variants(vocab, result):
    without = generate(vocab, replace(CONFIG, count_ratio=0.0, eval_count_size=0))
    assert [(s.question, s.calls) for s in without.eval] == [(s.question, s.calls) for s in result.eval]
    assert without.plan == result.plan


def test_train_has_count_share_and_no_eval_only_templates(result):
    counted = [s for s in result.train if s.group == COUNT_GROUP]
    assert 0.04 < len(counted) / len(result.train) < 0.12
    assert {COUNT_ROLES[s.template_id] for s in counted} == {"seen"}
    assert not any(s.group == COUNT_GROUP for s in result.eval)  # 기본 평가에는 없다


def test_labels_follow_the_confirmed_sets(vocab, result, counted_eval):
    samples, _, _ = counted_eval
    sets = {s.ids: s for s in count_sets(vocab)}
    for sample in [*result.train, *samples]:
        if sample.group != COUNT_GROUP:
            continue
        arguments = sample.calls[0].arguments
        role = COUNT_ROLES[sample.template_id]
        if role == "control":  # 개수 표현이 없으면 본부 이름(또는 전체 생략)
            assert not re.search(r"\d+기", sample.question)
            ids = arguments.get("facility_ids")
            assert ids is None or (len(ids) == 1 and ids[0] in vocab.headquarters)
            continue
        item = sets[tuple(arguments["facility_ids"])]
        assert f"{item.n}기" in sample.question
        members = [
            f.facility_id for f in vocab.facilities if item.headquarters in (None, f.headquarters)
        ]  # 본부 또는 전체
        if item.kind.endswith("_registered"):  # 마스터 사업명이 빈 설비(AA-X05)는 등재 집합에 없다
            assert set(item.ids) == {f.facility_id for f in vocab.facilities if f.project_name} & set(members)
        else:
            assert list(item.ids) == members  # 미등재 포함 전체


def test_eval_count_split_holdout_and_no_overlap(vocab, result, counted_eval):
    samples, _, existing = counted_eval
    assert len(samples) == CONFIG.eval_count_size
    assert {s.split for s in samples} == {SPLIT}
    questions = [s.question for s in samples]
    assert len(set(questions)) == len(questions) and not set(questions) & existing
    train_templates = {s.template_id for s in result.train}
    unseen = {s.template_id for s in samples if COUNT_ROLES[s.template_id] == "unseen"}
    assert unseen and not unseen & train_templates
    assert {s.template_id for s in samples if s.holdout == ("template",)} >= unseen
    assert {COUNT_ROLES[s.template_id] for s in samples} == {"seen", "unseen", "control"}
    # 모든 설비 도구가 평가 세트에 있다
    assert len({s.calls[0].name for s in samples}) == 6


def test_period_spans_both_sides_of_2026_04(counted_eval):
    samples, _, _ = counted_eval
    starts = [s.calls[0].arguments["start_date"] for s in samples]
    assert any(d < "2026-04" for d in starts) and any(d >= "2026-04" for d in starts)


def test_every_selected_id_resolves(vocab, counted_eval):
    samples, _, _ = counted_eval
    for sample in samples:
        ids = sample.calls[0].arguments.get("facility_ids")
        assert not hasattr(expand_facilities(ids, vocab.facility_infos()), "message")


def test_tags_only_on_eval_count_records(vocab, result, counted_eval):
    samples, _, _ = counted_eval
    assert all(s.tags for s in samples)
    record = to_record(samples[0], "s", vocab.tools, thinking=False)
    assert record["meta"]["tags"] == list(samples[0].tags)
    assert "tags" not in to_record(result.eval[0], "s", vocab.tools, thinking=False)["meta"]


def test_summary_records_ratio_basis_and_coverage(vocab, result, counted_eval):
    samples, rejected, _ = counted_eval
    summary = count_summary(vocab, CONFIG, result.train, samples, TEMPLATES, rejected)
    train = summary["train"]
    assert train["ratio_config"] == CONFIG.count_ratio and train["ratio_actual"] > 0
    assert set(train["by_tool"]) == set(train["share_within_tool"])
    assert summary["eval_count"]["coverage"]["passed"] is True
    assert summary["eval_count"]["samples"] == CONFIG.eval_count_size
    assert summary["eval_count"]["shape"]["shape_visible"] > 0


def test_eval_seed_redraws_the_count_evaluation_too(vocab, result):
    existing = {s.question for s in [*result.train, *result.eval]}
    base, _ = generate_count_eval(vocab, CONFIG, TEMPLATES, existing)
    same, _ = generate_count_eval(vocab, replace(CONFIG, eval_seed=0), TEMPLATES, existing)
    other, _ = generate_count_eval(vocab, replace(CONFIG, eval_seed=99), TEMPLATES, existing)
    assert [(s.question, s.calls) for s in same] == [(s.question, s.calls) for s in base]
    assert {s.question for s in other} != {s.question for s in base}
