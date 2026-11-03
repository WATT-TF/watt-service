"""패러프레이즈 세트: 합성 생성기의 평가 샘플(홀드아웃 템플릿·별칭)을 유형별로 같은 수만큼 뽑는다.

공개 질문은 가까운 문장을 버리는 데만 쓴다(`too_close_filter`). 유형 = 생성기 그룹(도구 이름·mixed·refuse·count_expr).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from watt_ai.ext.finetune.compose import build_datasets
from watt_ai.ext.finetune.generate import GenerationConfig, Sample
from watt_ai.ext.finetune.templates import TEMPLATES, Call
from watt_ai.ext.finetune.vocab import Vocabulary

DEFAULT_EVAL_SEED = 20261103  # 학습 세트(seed 20261028)와 다른 평가 문장 추출


@dataclass(frozen=True)
class ParaItem:
    item_id: str
    question: str
    group: str
    template_id: str
    holdout: tuple[str, ...]
    plans: tuple[tuple[Call, ...], ...]  # 정답 계획(첫째)과 함께 인정하는 다른 계획


def to_item(index: int, sample: Sample) -> ParaItem:
    return ParaItem(
        f"PP-{index:04d}",
        sample.question,
        sample.group,
        sample.template_id,
        sample.holdout,
        (sample.calls, *sample.alternatives),
    )


def stratify(samples: Sequence[Sample], per_group: int) -> list[Sample]:
    """그룹마다 앞에서 `per_group`개(생성 순서가 이미 시드 무작위). 그룹 순서는 이름순."""
    groups: dict[str, list[Sample]] = defaultdict(list)
    for sample in samples:
        if len(groups[sample.group]) < per_group:
            groups[sample.group].append(sample)
    return [s for name in sorted(groups) for s in groups[name]]


def build_items(
    vocab: Vocabulary,
    *,
    per_group: int,
    eval_seed: int = DEFAULT_EVAL_SEED,
    reject: Callable[[str], bool] | None = None,
) -> list[ParaItem]:
    config = replace(GenerationConfig(), eval_seed=eval_seed)
    datasets = build_datasets(vocab, config, TEMPLATES, reject)
    samples = stratify([*datasets.generated.eval, *datasets.eval_count], per_group)
    return [to_item(i, s) for i, s in enumerate(samples, start=1)]
