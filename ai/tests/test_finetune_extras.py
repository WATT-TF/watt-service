"""추가 학습 템플릿(kn_*·gh_*): 그룹 표지, 학습 전용, 라벨 규칙. 설비는 합성 표를 쓴다."""

import re
from datetime import date

import pytest

from watt_ai.ext.finetune.generate import CallChecker, GenerationConfig, generate
from watt_ai.ext.finetune.slots import SlotSampler
from watt_ai.ext.finetune.templates import TEMPLATES
from watt_ai.ext.finetune.templates.counted import _BUILDERS
from watt_ai.ext.finetune.templates.extras import EXTRA_GROUPS, GHOST_GROUP, KEEP_NAME_GROUP
from watt_ai.ext.finetune.vocab import build_vocabulary
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo


@pytest.fixture(scope="module")
def vocab():
    tools = registry.declarations()
    hq_a, hq_b = next(t for t in tools if t["function"]["name"] == "list_facilities")["function"]["parameters"][
        "properties"
    ]["headquarters"]["enum"][:2]
    infos = [
        FacilityInfo("AA-X01", "가람태양광#1", "가람 #1 태양광", hq_a, "지상형"),
        FacilityInfo("AA-X02", "가람 수상태양광", "가람 수상태양광", hq_a, "수상형"),
        FacilityInfo("BB-X01", "나래태양광", "나래 태양광", hq_b, "지상형"),
    ]
    periods = {i.facility_id: (date(2023, 11, 1), date(2026, 8, 31)) for i in infos}
    return build_vocabulary(infos, periods, tools)


def test_every_tool_builder_gets_both_extra_templates():
    abbrs = {abbr for abbr, _ in _BUILDERS.values()}
    assert {f"kn_{a}" for a in abbrs} | {f"gh_{a}" for a in abbrs} == {
        tid for tid, t in TEMPLATES.items() if t.group in EXTRA_GROUPS
    }
    assert all(TEMPLATES[tid].train_only for tid, t in TEMPLATES.items() if t.group in EXTRA_GROUPS)


def test_templates_follow_the_label_rules(vocab):
    import random

    rng = random.Random(3)
    sampler = SlotSampler(vocab, rng, {f.facility_id: f.aliases for f in vocab.facilities})
    checker = CallChecker(vocab)
    ids = {f.facility_id for f in vocab.facilities}
    for _tid, t in sorted(TEMPLATES.items()):
        if t.group not in EXTRA_GROUPS:
            continue
        for _ in range(20):
            question, calls, *_ = t.fill(sampler)
            (call,) = [checker.canonical(c) for c in calls]
            if t.group == KEEP_NAME_GROUP:  # 개수 표현 없이 정식 본부·설치유형 이름 하나
                assert call.name != "refuse" and not re.search(r"\d+기", question)
                (name,) = call.arguments["facility_ids"]
                assert name in set(vocab.headquarters) | set(vocab.install_types)
            else:  # 없는 설비: 설비 ID를 만들지 않고 refuse(item_not_in_data)
                assert t.group == GHOST_GROUP and call.name == "refuse"
                assert call.arguments["reason"] == "item_not_in_data"
                assert not any(i in question for i in ids)


def test_extras_do_not_enter_the_default_training_draw(vocab):
    result = generate(
        vocab, GenerationConfig(seed=5, train_size=300, eval_size=80, refuse_ratio=0.2, eval_count_size=0)
    )
    assert not {s.group for s in result.train} & EXTRA_GROUPS
