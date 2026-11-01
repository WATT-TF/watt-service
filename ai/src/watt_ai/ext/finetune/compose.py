"""학습·평가 세트 조립: `count_mode`와 추가 학습 샘플(이름 유지·없는 설비 거부)을 한곳에서 정한다.

- replace(기본, e3까지): `generate()` 결과 그대로. 개수 표현이 train_size 안에서 다른 샘플을 대체한다.
- add(e4): 평가(eval·eval_count)는 replace 경로로 그대로 만들어 질문·정답이 e3와 같다. 학습은
  개수 표현 없이 train_size를 채운 본체(= e2 학습)에 replace 경로의 개수 표현 샘플을 더하고, 추가 샘플을 얹는다.
  학습 문장은 eval·eval_count 문장과 겹치지 않게 뽑는다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from .count_eval import generate_count_eval
from .generate import CallChecker, Generated, GenerationConfig, Reject, Sample, _draw, _seeded, generate
from .slots import SlotSampler
from .templates import TEMPLATES, Template
from .templates.counted import COUNT_GROUP
from .templates.extras import GHOST_GROUP, KEEP_NAME_GROUP
from .vocab import Vocabulary

COUNT_MODES = ("replace", "add")


@dataclass(frozen=True)
class Datasets:
    generated: Generated  # 최종 train(추가 샘플 포함)·eval
    eval_count: list[Sample]
    rejected_count: int
    composition: dict[str, Any]


def _either(first: Reject | None, second: Callable[[str], bool]) -> Reject:
    return lambda question: second(question) or (first is not None and first(question))


def _extras(
    vocab: Vocabulary,
    config: GenerationConfig,
    templates: Mapping[str, Template],
    generated: Generated,
    group: str,
    size: int,
    taken: set[str],
    reject: Reject | None,
) -> list[Sample]:
    if size <= 0:
        return []
    pool = [t for t in templates.values() if t.group == group]
    rng = _seeded(config.seed, f"extra:{group}")

    def accept(template, question, calls, _used, alternatives) -> Sample | None:
        if question in taken or (reject is not None and reject(question)):
            return None
        taken.add(question)
        return Sample(question, calls, template.template_id, template.group, "train", (), alternatives)

    sampler = SlotSampler(vocab, rng, generated.plan.train_aliases)
    drawn = _draw(size, rng, sampler, pool, 0.0, CallChecker(vocab), accept)
    if len(drawn) < size:
        raise RuntimeError(f"추가 학습 샘플을 채우지 못함({group}): {len(drawn)}/{size}")
    return drawn


def build_datasets(
    vocab: Vocabulary,
    config: GenerationConfig,
    templates: Mapping[str, Template] = TEMPLATES,
    reject: Reject | None = None,
) -> Datasets:
    if config.count_mode not in COUNT_MODES:
        raise ValueError(f"count_mode는 {COUNT_MODES} 중 하나: {config.count_mode!r}")
    if config.count_mode == "replace" and (config.keep_name_size or config.ghost_size):
        raise ValueError("keep_name_size·ghost_size는 count_mode=add에서만 쓴다")
    legacy = generate(vocab, config, templates, reject)
    existing = {s.question for s in [*legacy.train, *legacy.eval]}
    eval_count, rejected_count = generate_count_eval(vocab, config, templates, existing, reject)
    if config.count_mode == "replace":
        composition = {"count_mode": "replace", "train_total": len(legacy.train)}
        return Datasets(legacy, eval_count, rejected_count, composition)

    evaluation = {s.question for s in [*legacy.eval, *eval_count]}
    base = generate(
        vocab,
        replace(config, count_ratio=0.0, eval_count_size=0),
        templates,
        _either(reject, evaluation.__contains__),
    )
    counted = [s for s in legacy.train if s.group == COUNT_GROUP]
    taken = {s.question for s in [*base.train, *counted]} | evaluation
    keep = _extras(vocab, config, templates, legacy, KEEP_NAME_GROUP, config.keep_name_size, taken, reject)
    ghost = _extras(vocab, config, templates, legacy, GHOST_GROUP, config.ghost_size, taken, reject)
    train = [*base.train, *counted, *keep, *ghost]
    questions = Counter(s.question for s in train)
    if overlap := sorted(q for q in questions if q in evaluation) or [q for q, n in questions.items() if n > 1]:
        raise RuntimeError(f"학습 문장이 평가와 겹치거나 중복됨: {len(overlap)}건")
    generated = Generated(train, legacy.eval, legacy.plan, base.rejected_public)
    composition = {
        "count_mode": "add",
        "base": len(base.train),
        "count_expression": len(counted),
        "keep_name": len(keep),
        "ghost_refuse": len(ghost),
        "train_total": len(train),
        "note": "eval·eval_count는 replace 경로(e3와 같은 질문·정답). 학습 문장은 eval·eval_count와 겹치지 않는다",
    }
    return Datasets(generated, eval_count, rejected_count, composition)
