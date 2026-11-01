"""run JSON에서 한 도구의 불일치 문항을 뽑아 정답과 예측을 나란히 본다(모델 재호출 없음).

- patterns: 그 도구를 정답에 포함한 불일치 문항에서, 예측한 그 도구 호출의 인자 모양별 건수
  (인자 이름과 값. 설비·기간처럼 문항마다 다른 값도 그대로 센다)
- examples: 불일치 문항 앞에서 n건(질문·정답·함께 인정한 계획·예측·출처·스키마 오류)
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

_NO_CALL = "(이 도구 호출 없음)"


def _arguments_key(arguments: dict[str, Any]) -> str:
    return json.dumps(arguments, ensure_ascii=False, sort_keys=True)


def mismatches(result: dict[str, Any], tool: str, n: int = 5, criterion: str = "strict") -> dict[str, Any]:
    targets = [
        s for s in result["samples"] if s["expected"] is not None and any(c["name"] == tool for c in s["expected"])
    ]
    wrong = [s for s in targets if not s["args_exact"][criterion]]
    patterns: Counter[str] = Counter()
    for sample in wrong:
        calls = [c for c in sample["predicted"] if c["name"] == tool]
        patterns.update([_arguments_key(c["arguments"]) for c in calls] or [_NO_CALL])
    return {
        "label": result.get("label"),
        "tool": tool,
        "criterion": criterion,
        "n_expected": len(targets),
        "n_mismatch": len(wrong),
        "patterns": dict(patterns.most_common()),
        "templates": dict(Counter(s["meta"].get("template_id") for s in wrong).most_common()),
        "examples": [
            {
                key: sample.get(key)
                for key in (
                    "index",
                    "question",
                    "expected",
                    "also_accept",
                    "predicted",
                    "parse_source",
                    "schema_errors",
                )
            }
            for sample in wrong[:n]
        ],
    }


def to_text(report: dict[str, Any]) -> str:
    lines = [
        f"[{report['label']}] {report['tool']} ({report['criterion']}): "
        f"인자 불일치 {report['n_mismatch']}/{report['n_expected']}",
        "템플릿별: " + json.dumps(report["templates"], ensure_ascii=False),
        "예측 인자 모양(건수):",
        *(f"  {count:4d}  {pattern}" for pattern, count in report["patterns"].items()),
    ]
    for ex in report["examples"]:
        lines += [
            f"\n#{ex['index']} {ex['question']}",
            "  정답      " + json.dumps(ex["expected"], ensure_ascii=False),
            *("  함께 인정 " + json.dumps(plan, ensure_ascii=False) for plan in ex["also_accept"] or ()),
            f"  예측({ex['parse_source']}) " + json.dumps(ex["predicted"], ensure_ascii=False),
            *(["  스키마 오류 " + "; ".join(ex["schema_errors"])] if ex["schema_errors"] else []),
        ]
    return "\n".join(lines)
