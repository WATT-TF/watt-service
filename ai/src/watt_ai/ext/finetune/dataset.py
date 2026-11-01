"""샘플 → 학습 레코드(JSONL 한 줄), 생성 결과 요약(건수·도구별 분포·분할 규칙)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from typing import Any

from .coverage import check_coverage
from .generate import Generated, GenerationConfig, Sample
from .profile import ModelProfile
from .render import messages, render_completion, render_prompt
from .templates import Template

# 정답 인정 범위(평가 채점과 함께 읽는다). summary.json에 그대로 남긴다.
ANSWER_POLICY = (
    "정답은 tool_calls(학습 목표)와 meta.also_accept(같은 답을 얻는 다른 타당한 계획, 평가에서만 인정) 중 어느 것이든 된다",
    "도구를 부르지 않고 답한 응답은 system 프롬프트 설비표로 답할 수 있는 질문이어도 오답이다"
    "(모든 답은 도구 실행 결과를 근거로 해야 한다)",
)


def to_record(sample: Sample, system: str, tools: Sequence[dict[str, Any]], *, thinking: bool) -> dict[str, Any]:
    """TRL prompt-completion 형식 + 확인용 대화·메타."""
    meta: dict[str, Any] = {
        "template_id": sample.template_id,
        "group": sample.group,
        "split": sample.split,
        "holdout": list(sample.holdout),
        # 평가에서 tool_calls와 함께 정답으로 인정할 다른 계획(학습 목표 아님)
        "also_accept": [[{"name": c.name, "arguments": c.arguments} for c in plan] for plan in sample.alternatives],
    }
    if sample.tags:  # 표지가 있는 샘플(개수 표현 평가 세트)만. 없으면 기존 레코드와 바이트가 같다
        meta["tags"] = list(sample.tags)
    return {
        "prompt": render_prompt(system, tools, sample.question, thinking=thinking),
        "completion": render_completion(sample.calls, thinking=thinking),
        "messages": messages(system, sample.question, sample.calls),
        "meta": meta,
    }


def _distribution(samples: Sequence[Sample]) -> dict[str, Any]:
    calls = Counter(c.name for s in samples for c in s.calls)
    reasons = Counter(c.arguments.get("reason") for s in samples for c in s.calls if c.name == "refuse")
    return {
        "samples": len(samples),
        "refuse_samples": sum(s.group == "refuse" for s in samples),
        "multi_call_samples": sum(len(s.calls) > 1 for s in samples),
        "calls_by_tool": dict(sorted(calls.items())),
        "samples_by_group": dict(sorted(Counter(s.group for s in samples).items())),
        "refuse_reasons": dict(sorted(reasons.items())),
        "holdout_reasons": dict(sorted(Counter("+".join(s.holdout) for s in samples if s.holdout).items())),
        "templates_used": len({s.template_id for s in samples}),
        "samples_by_template": dict(sorted(Counter(s.template_id for s in samples).items())),
    }


def summarize(
    result: Generated,
    config: GenerationConfig,
    *,
    thinking: bool,
    prompt_version: str,
    tool_names: Sequence[str],
    templates: Mapping[str, Template],
    profile: ModelProfile,
) -> dict[str, Any]:
    plan = result.plan
    return {
        "config": asdict(config),
        "render": profile.summary_render(thinking=thinking, prompt_version=prompt_version),
        "tools": list(tool_names),
        "split_rule": {
            "unit": "template_and_alias_holdout",
            "eval_only_templates": sorted(plan.eval_templates),
            "eval_only_aliases": {fid: list(names) for fid, names in plan.eval_aliases.items() if names},
            "train_templates": sorted({s.template_id for s in result.train}),
            "train_only_templates": sorted(tid for tid, t in templates.items() if t.train_only),
            "rejected_as_close_to_public": result.rejected_public,
        },
        "answer_policy": list(ANSWER_POLICY),
        "train": _distribution(result.train),
        "eval": _distribution(result.eval),
        "feature_coverage": check_coverage(result.train, result.eval, plan.eval_templates, templates),
    }
