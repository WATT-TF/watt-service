"""기능 조합 커버리지: 홀드아웃 템플릿이 묻는 기능이 학습 세트에 최소 1건 있는지.

홀드아웃은 문구를 감추려는 것이지 기능 조합(도구·인자 조합, 템플릿이 밝힌 질의 기능)까지 감추려는 것이 아니다.
조합이 학습에 하나도 없으면 평가는 문구 일반화가 아니라 처음 보는 기능을 재게 된다(e1 회귀 3건의 원인).

- 호출 모양: 샘플 정답의 (도구, 인자 이름 정렬) 목록. 값은 보지 않는다.
- 질의 기능: 템플릿 `feature` 태그. 호출 모양만으로 구별되지 않는 것(예: SMP 한 종류의 최고일·최저일)을 적는다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from .generate import Sample
from .templates import Template


def signature(sample: Sample) -> str:
    """정답 호출 모양. 예: `get_daily_ranking(condition_metric,end_date,...)` — 여러 호출이면 ` + `로 잇는다."""
    return " + ".join(f"{c.name}({','.join(sorted(c.arguments))})" for c in sample.calls)


def check_coverage(
    train: Sequence[Sample],
    eval_samples: Sequence[Sample],
    eval_templates: frozenset[str],
    templates: Mapping[str, Template],
) -> dict[str, Any]:
    """홀드아웃 템플릿마다 평가 샘플의 호출 모양·질의 기능이 학습에 몇 건 있는지. 0건이 있으면 passed=False."""
    train_shapes = Counter(signature(s) for s in train)
    train_features = Counter(templates[s.template_id].feature for s in train if templates[s.template_id].feature)
    report: dict[str, Any] = {}
    for template_id in sorted(eval_templates):
        shapes = sorted({signature(s) for s in eval_samples if s.template_id == template_id})
        feature = templates[template_id].feature
        entry: dict[str, Any] = {"call_shapes": {shape: train_shapes[shape] for shape in shapes}}
        if feature:
            entry["feature"] = {feature: train_features[feature]}
        entry["covered"] = all(entry["call_shapes"].values()) and all(entry.get("feature", {}).values())
        report[template_id] = entry
    uncovered = [tid for tid, entry in report.items() if not entry["covered"]]
    return {
        "rule": "홀드아웃 템플릿의 평가 샘플 호출 모양(도구·인자 이름)과 템플릿 feature가 학습에 1건 이상",
        "passed": not uncovered,
        "uncovered": uncovered,
        "templates": report,
    }
