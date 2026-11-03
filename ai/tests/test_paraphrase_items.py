"""패러프레이즈 세트 구성(`eval.paraphrase.items`): 유형별 층화와 정답 계획 묶음."""

from __future__ import annotations

from watt_ai.eval.paraphrase.items import stratify, to_item
from watt_ai.ext.finetune.generate import Sample
from watt_ai.ext.finetune.templates import Call


def _sample(group: str, n: int) -> Sample:
    call = Call("get_generation", {"start_date": "2025-01-01"})
    alt = (Call("get_generation", {"start_date": "2025-01"}),)
    return Sample(f"질문 {group} {n}", (call,), f"t_{group}", group, "eval", ("alias",), (alt,))


def test_stratify_takes_first_n_per_group_in_name_order():
    samples = [_sample("b", 1), _sample("a", 1), _sample("b", 2), _sample("b", 3), _sample("a", 2)]
    picked = stratify(samples, 2)
    assert [s.question for s in picked] == ["질문 a 1", "질문 a 2", "질문 b 1", "질문 b 2"]


def test_item_keeps_gold_plan_first_then_alternatives():
    item = to_item(7, _sample("a", 1))
    assert item.item_id == "PP-0007"
    assert [p[0].arguments["start_date"] for p in item.plans] == ["2025-01-01", "2025-01"]
