"""add 모드 조립: eval·eval_count 불변, 학습은 본체 + 개수 표현 + 추가 샘플, 평가와 문장 분리. 설비는 합성 표를 쓴다."""

import re
from dataclasses import replace
from datetime import date

import pytest

from watt_ai.ext.finetune.compose import build_datasets
from watt_ai.ext.finetune.generate import GenerationConfig
from watt_ai.ext.finetune.templates import TEMPLATES
from watt_ai.ext.finetune.templates.counted import COUNT_GROUP
from watt_ai.ext.finetune.templates.extras import GHOST_GROUP, KEEP_NAME_GROUP
from watt_ai.ext.finetune.vocab import build_vocabulary
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo

CONFIG = GenerationConfig(seed=7, train_size=500, eval_size=120, refuse_ratio=0.25, eval_count_size=60)
ADD = replace(CONFIG, count_mode="add", keep_name_size=40, ghost_size=30)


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
    return build_vocabulary(infos, periods, tools)


@pytest.fixture(scope="module")
def old(vocab):
    return build_datasets(vocab, CONFIG)


@pytest.fixture(scope="module")
def new(vocab):
    return build_datasets(vocab, ADD)


def _key(samples):
    return [(s.question, s.calls, s.template_id) for s in samples]


def test_eval_and_eval_count_are_identical_to_replace_mode(old, new):
    assert _key(new.generated.eval) == _key(old.generated.eval)
    assert _key(new.eval_count) == _key(old.eval_count)
    assert new.generated.plan == old.generated.plan


def test_train_is_base_plus_counts_plus_extras(old, new):
    c = new.composition
    counted = [s for s in old.generated.train if s.group == COUNT_GROUP]
    assert c["base"] == CONFIG.train_size  # 개수 표현이 다른 샘플을 대체하지 않는다
    assert c["count_expression"] == len(counted)
    assert (c["keep_name"], c["ghost_refuse"]) == (40, 30)
    assert len(new.generated.train) == c["train_total"] == CONFIG.train_size + len(counted) + 70
    assert {q for q in map(lambda s: s.question, counted)} <= {s.question for s in new.generated.train}


def test_train_does_not_overlap_evaluation(new):
    train = [s.question for s in new.generated.train]
    evaluation = {s.question for s in [*new.generated.eval, *new.eval_count]}
    assert len(set(train)) == len(train)
    assert not evaluation & set(train)


def test_extras_follow_the_label_rules(vocab, new):
    hqs, kinds = set(vocab.headquarters), set(vocab.install_types)
    ids = {f.facility_id for f in vocab.facilities}
    keep = [s for s in new.generated.train if s.group == KEEP_NAME_GROUP]
    ghost = [s for s in new.generated.train if s.group == GHOST_GROUP]
    for s in keep:  # 개수 표현 없이 정식 본부·설치유형 이름 하나
        (arg,) = s.calls[0].arguments["facility_ids"]
        assert arg in hqs | kinds and not re.search(r"\d+기", s.question)
    for s in ghost:  # 마스터에 없는 설비는 ID를 만들지 않고 refuse
        (c,) = s.calls
        assert (c.name, c.arguments["reason"]) == ("refuse", "item_not_in_data")
        assert not any(i in s.question for i in ids)
    assert keep and ghost


def test_extras_stay_out_of_holdout_and_base_draw(old, new):
    base_templates = {s.template_id for s in new.generated.train if s.group not in (KEEP_NAME_GROUP, GHOST_GROUP)}
    assert not {t for t in base_templates if TEMPLATES[t].group in (KEEP_NAME_GROUP, GHOST_GROUP)}
    assert not {s.template_id for s in new.generated.eval} & {t for t, v in TEMPLATES.items() if v.train_only}


def test_option_validation(vocab):
    with pytest.raises(ValueError):
        build_datasets(vocab, replace(CONFIG, count_mode="mix"))
    with pytest.raises(ValueError):
        build_datasets(vocab, replace(CONFIG, ghost_size=5))
