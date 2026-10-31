"""개수 표현("N기") 평가 세트(eval_count.jsonl) 생성과 학습 비율 요약.

구성(건수 비율): 학습에 없는 문구 틀(`unseen`, 템플릿 홀드아웃) 50% · 학습 템플릿의 새 조합(`seen`) 35% ·
대조군(`control`, 같은 문구에서 개수 표현만 뺌 → 본부 이름) 15%. 학습·기본 평가에 나온 문장은 다시 쓰지 않는다.
기본 평가(eval.jsonl)와 난수·템플릿 풀이 다르므로 그쪽 바이트는 그대로다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace
from typing import Any

from .counts import CountSet, baseline_ids, count_sets
from .coverage import check_coverage
from .generate import CallChecker, GenerationConfig, Reject, Sample, _draw, _seeded
from .slots import SlotSampler
from .templates import Template
from .templates.counted import COUNT_GROUP, COUNT_ROLES, ROLE_CONTROL, ROLE_SEEN, ROLE_UNSEEN
from .vocab import Vocabulary

SPLIT = "eval_count"
_SHARES = ((ROLE_UNSEEN, 0.5), (ROLE_SEEN, 0.35), (ROLE_CONTROL, 0.15))
SHAPE_VISIBLE, SHAPE_HIDDEN = "shape_visible", "shape_hidden"
_HIDDEN_KEEP = 0.35  # shape_hidden 후보를 받아들이는 확률(나머지는 다시 뽑는다)


def _tags(vocab: Vocabulary, sets: Sequence[CountSet], sample: Sample, role: str) -> tuple[str, ...]:
    """역할·집합 종류·정규화 후 구별 여부.

    `shape_hidden`: 개수 표현을 무시하고 본부 이름으로 답해도 펼친 설비 집합이 같아 plan_accuracy 정규화가 못 가린다.
    """
    if role == ROLE_CONTROL:
        return (ROLE_CONTROL,)
    ids = tuple(sample.calls[0].arguments["facility_ids"])
    found = next(s for s in sets if s.ids == ids)
    visible = frozenset(ids) != baseline_ids(vocab, found)
    return (role, found.kind, SHAPE_VISIBLE if visible else SHAPE_HIDDEN)


def generate_count_eval(
    vocab: Vocabulary,
    config: GenerationConfig,
    templates: Mapping[str, Template],
    existing: Collection[str],
    reject: Reject | None = None,
) -> tuple[list[Sample], int]:
    """(샘플, 공개 질문과 비슷해 버린 후보 수). existing: 이미 쓴 질의 문장(학습·기본 평가)."""
    if config.eval_count_size <= 0:
        return [], 0
    checker, sets = CallChecker(vocab), count_sets(vocab)
    seen, rejected = set(existing), 0
    all_aliases = {f.facility_id: f.aliases for f in vocab.facilities}
    samples: list[Sample] = []
    sizes = {role: round(config.eval_count_size * share) for role, share in _SHARES}
    sizes[ROLE_UNSEEN] += config.eval_count_size - sum(sizes.values())
    for role, size in sizes.items():
        pool = [t for t in templates.values() if t.group == COUNT_GROUP and COUNT_ROLES.get(t.template_id) == role]
        rng = _seeded(config.eval_seed or config.seed, f"eval_count:{role}")

        def accept(template, question, calls, _used, alternatives, role=role, rng=rng) -> Sample | None:
            nonlocal rejected
            if question in seen:
                return None
            if reject is not None and reject(question):
                rejected += 1
                return None
            tags = _tags(vocab, sets, Sample(question, calls, "", "", SPLIT, ()), role)
            if SHAPE_HIDDEN in tags and rng.random() >= _HIDDEN_KEEP:
                return None  # 구별 못 하는 집합은 일부만 둔다
            seen.add(question)
            holdout = () if role == ROLE_SEEN else ("template",)
            sample = Sample(question, calls, template.template_id, template.group, SPLIT, holdout, alternatives)
            return replace(sample, tags=tags)

        samples.extend(_draw(size, rng, SlotSampler(vocab, rng, all_aliases), pool, 0.0, checker, accept))
    if len(samples) < config.eval_count_size:
        raise RuntimeError(f"개수 표현 평가 세트를 채우지 못함: {len(samples)}/{config.eval_count_size}")
    return samples, rejected


def count_summary(
    vocab: Vocabulary,
    config: GenerationConfig,
    train: Sequence[Sample],
    eval_count: Sequence[Sample],
    templates: Mapping[str, Template],
    rejected_public: int,
) -> dict[str, Any]:
    """학습 비율 근거와 평가 세트 구성. 숫자는 모두 생성 결과에서 센다."""
    counted = [s for s in train if s.group == COUNT_GROUP]
    tool_of = lambda s: s.calls[0].name
    train_by_tool = Counter(tool_of(s) for s in train if s.group != COUNT_GROUP and s.calls[0].name != "refuse")
    counted_by_tool = Counter(tool_of(s) for s in counted)
    sets = count_sets(vocab)
    used = {s.template_id for s in eval_count}
    return {
        "rule": "개수 표현이 있으면 그 개수의 설비 ID를 나열, 없으면 본부 이름(DEC-20261028-04 2절). 집합은 마스터에서 계산",
        "sets": [
            {"kind": s.kind, "n": s.n, "ids": list(s.ids), "scopes": list(s.scopes), "example": s.phrases()[0]}
            for s in sets
        ],
        "train": {
            "ratio_config": config.count_ratio,
            "samples": len(counted),
            "ratio_actual": round(len(counted) / len(train), 4),
            "by_tool": dict(sorted(counted_by_tool.items())),
            "share_within_tool": {
                tool: round(counted_by_tool[tool] / (counted_by_tool[tool] + train_by_tool[tool]), 4)
                for tool in sorted(counted_by_tool)
            },
            "by_kind": dict(sorted(Counter(_kind(vocab, s) for s in counted).items())),
            "rationale": (
                "개수 표현은 질의 문구의 한 형태라 소수 변형으로 둔다. 전체 train의 count_ratio만큼 따로 뽑아(도구 6종 균등) "
                "도구마다 학습 샘플의 10%대(share_within_tool)가 개수 표현이 되게 하고, 나머지는 기존 분포(본부 이름·전체 생략)가 그대로 "
                "대조 역할을 한다. 거부·조회 그룹 비율은 count_ratio 몫을 뺀 나머지에서 기존 규칙대로 나뉜다"
            ),
        },
        "eval_count": {
            "split": SPLIT,
            "samples": len(eval_count),
            "by_role": dict(sorted(Counter(COUNT_ROLES[s.template_id] for s in eval_count).items())),
            "by_tool": dict(sorted(Counter(tool_of(s) for s in eval_count).items())),
            "by_kind": dict(sorted(Counter(t for s in eval_count for t in s.tags[1:2] or ("control",)).items())),
            "shape": dict(sorted(Counter(t for s in eval_count for t in s.tags if t.startswith("shape_")).items())),
            "unseen_templates": sorted(t for t in used if COUNT_ROLES[t] == ROLE_UNSEEN),
            "rejected_as_close_to_public": rejected_public,
            "note": "shape_hidden: 본부 이름으로 답해도 펼친 설비 집합이 같아 strict·lenient가 구별하지 못한다",
            "coverage": check_coverage(train, eval_count, frozenset(used), templates),
        },
    }


def _kind(vocab: Vocabulary, sample: Sample) -> str:
    ids = tuple(sample.calls[0].arguments["facility_ids"])
    return next(s.kind for s in count_sets(vocab) if s.ids == ids)
