"""문항 채점과 집계: 전체, 도구별, refuse 사유별, 홀드아웃 요소별, 응답시간.

- tool_match: 호출한 도구 이름의 다중집합이 정답과 같음
- args_exact: 정규화한 호출의 다중집합이 정답과 같음(도구 이름 포함)
  정답은 expected 하나와 생성기가 함께 인정한 계획(alternatives) 중 어느 것이든 된다.
- schema_valid: 응답에 호출이 하나 이상 있고 모든 호출이 선언 스키마·설비 펼침·기간 해석을 통과
정답이 없는 문항(공개 질문)은 tool_match·args_exact를 None으로 두고 비율 계산에서 뺀다.

채점 기준(`CRITERIA`): strict(주 지표)는 서버가 `tool_calls` 필드로 돌려준 호출만 인정한다.
lenient는 서버 파서가 못 읽어 본문 `<tool_call>`에 남은 호출도 인정한다. 두 기준 값이 벌어진 만큼이 서빙 파서 문제의 크기다.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from .normalize import Normalizer
from .types import EvalItem, Prediction

REFUSE = "refuse"
REFUSE_REASONS = ("item_not_in_data", "period_out_of_range")
PRIMARY = "strict"
CRITERIA: dict[str, tuple[str, ...]] = {
    "strict": ("tool_calls",),  # 응답 tool_calls 필드에서 읽은 호출만
    "lenient": ("tool_calls", "content"),  # 본문 <tool_call>에서 찾은 호출도 인정
}
CRITERIA_TEXT = {
    "strict": "응답 tool_calls 필드에서 읽은 호출만 인정(주 지표)",
    "lenient": "서버 파서가 못 읽어 본문 <tool_call>에 남은 호출도 인정",
}


@dataclass(frozen=True)
class SampleScore:
    item: EvalItem
    prediction: Prediction
    calls: tuple  # 이 기준에서 인정한 호출
    schema_errors: tuple[str, ...]
    schema_valid: bool
    tool_match: bool | None
    args_exact: bool | None


def score(item: EvalItem, prediction: Prediction, normalizer: Normalizer, criterion: str = PRIMARY) -> SampleScore:
    calls = prediction.calls if prediction.parse_source in CRITERIA[criterion] else ()
    errors = tuple(e for call in calls for e in normalizer.schema_errors(call))
    valid = bool(calls) and not errors
    if item.expected is None:
        return SampleScore(item, prediction, calls, errors, valid, None, None)
    names = any(Counter(c.name for c in calls) == Counter(c.name for c in plan) for plan in item.accepted)
    keys = Counter(map(normalizer.key, calls))
    exact = any(keys == Counter(map(normalizer.key, plan)) for plan in item.accepted)
    return SampleScore(item, prediction, calls, errors, valid, names, exact)


def _rate(values: Iterable[bool | None]) -> float | None:
    kept = [v for v in values if v is not None]
    return round(sum(kept) / len(kept), 4) if kept else None


def _summary(scores: Sequence[SampleScore]) -> dict[str, Any]:
    return {
        "n": len(scores),
        "tool_match": _rate(s.tool_match for s in scores),
        "args_exact": _rate(s.args_exact for s in scores),
        "schema_valid": _rate(s.schema_valid for s in scores),
    }


def _refuse_reasons(calls) -> set[str]:
    return {str(c.arguments.get("reason")) for c in calls if c.name == REFUSE}


def _percentile(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(q * len(ordered)) - 1)], 3)


def aggregate(scores: Sequence[SampleScore]) -> dict[str, Any]:
    expected_scores = [s for s in scores if s.item.expected is not None]
    overall = _summary(scores)
    sources = Counter(s.prediction.parse_source for s in scores)
    overall.update(
        {
            "parse_sources": dict(sorted(sources.items())),
            "request_errors": sources.get("error", 0),
            "refused_any": _rate(bool(_refuse_reasons(s.calls)) for s in scores),
        }
    )

    by_tool: dict[str, Any] = {}
    for tool in sorted({c.name for s in expected_scores for c in s.item.expected}):
        subset = [s for s in expected_scores if any(c.name == tool for c in s.item.expected)]
        by_tool[tool] = {
            **_summary(subset),
            "called": _rate(any(c.name == tool for c in s.calls) for s in subset),
        }

    by_reason: dict[str, Any] = {}
    for reason in REFUSE_REASONS:
        expected_r = [s for s in expected_scores if reason in _refuse_reasons(s.item.expected)]
        pred_r = [s for s in expected_scores if reason in _refuse_reasons(s.calls)]
        by_reason[reason] = {
            "expected_n": len(expected_r),
            "recall": _rate(reason in _refuse_reasons(s.calls) for s in expected_r),
            "refused_any": _rate(bool(_refuse_reasons(s.calls)) for s in expected_r),
            "predicted_n": len(pred_r),
            "precision": _rate(reason in _refuse_reasons(s.item.expected) for s in pred_r),
        }
    answerable = [s for s in expected_scores if not _refuse_reasons(s.item.expected)]
    by_reason["false_refusal"] = {
        "expected_n": len(answerable),
        "rate": _rate(bool(_refuse_reasons(s.calls)) for s in answerable),
    }

    by_holdout: dict[str, Any] = {}
    groups: dict[str, list[SampleScore]] = {}
    for s in expected_scores:
        groups.setdefault("+".join(s.item.meta.get("holdout") or []) or "none", []).append(s)
    for key in sorted(groups):
        by_holdout[key] = _summary(groups[key])

    latencies = [s.prediction.latency_s for s in scores if s.prediction.parse_source != "error"]
    latency = {
        "n": len(latencies),
        "mean_s": round(sum(latencies) / len(latencies), 3) if latencies else None,
        "p50_s": _percentile(latencies, 0.5),
        "p95_s": _percentile(latencies, 0.95),
        "max_s": round(max(latencies), 3) if latencies else None,
    }
    return {
        "overall": overall,
        "by_tool": by_tool,
        "by_refuse_reason": by_reason,
        "by_holdout": by_holdout,
        "latency": latency,
    }
