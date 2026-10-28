"""샘플 → 학습 레코드(JSONL 한 줄), 생성 결과 요약(건수·도구별 분포·분할 규칙)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from .generate import Generated, GenerationConfig, Sample
from .render import messages, render_completion, render_prompt


def to_record(sample: Sample, system: str, tools: Sequence[dict[str, Any]], *, thinking: bool) -> dict[str, Any]:
    """TRL prompt-completion 형식 + 확인용 대화·메타."""
    return {
        "prompt": render_prompt(system, tools, sample.question, thinking=thinking),
        "completion": render_completion(sample.calls, thinking=thinking),
        "messages": messages(system, sample.question, sample.calls),
        "meta": {
            "template_id": sample.template_id,
            "group": sample.group,
            "split": sample.split,
            "holdout": list(sample.holdout),
        },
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
    }


def summarize(
    result: Generated,
    config: GenerationConfig,
    *,
    thinking: bool,
    prompt_version: str,
    tool_names: Sequence[str],
) -> dict[str, Any]:
    plan = result.plan
    return {
        "config": asdict(config),
        "render": {"format": "qwen3_chat_template_tools", "thinking": thinking, "prompt_version": prompt_version},
        "tools": list(tool_names),
        "split_rule": {
            "unit": "template_and_alias_holdout",
            "eval_only_templates": sorted(plan.eval_templates),
            "eval_only_aliases": {fid: list(names) for fid, names in plan.eval_aliases.items() if names},
            "train_templates": sorted({s.template_id for s in result.train}),
            "rejected_as_close_to_public": result.rejected_public,
        },
        "train": _distribution(result.train),
        "eval": _distribution(result.eval),
    }
