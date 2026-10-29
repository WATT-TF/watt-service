"""평가 세트 읽기 → 모델 호출 → 채점 → run 단위 JSON.

- synthetic: 생성기 출력(`out/finetune/<split>.jsonl`)의 system·질문·정답 호출을 그대로 쓴다(학습과 같은 프롬프트·도구 선언).
- public: 05 공개 질문(평가 전용, 정답 호출 없음). system 프롬프트는 생성기와 같은 함수로 만든다.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from . import normalize
from .client import PlanClient
from .normalize import Normalizer
from .scoring import CRITERIA, CRITERIA_TEXT, PRIMARY, aggregate, score
from .types import EvalItem, PlannedCall, Prediction

SCHEMA = "plan_accuracy_run_v4"  # v3: also_accept·rescored, v4: confusion·by_argument·missed·arg_mismatch


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _calls(raw: Sequence[dict[str, Any]]) -> tuple[PlannedCall, ...]:
    return tuple(PlannedCall(c["function"]["name"], dict(c["function"]["arguments"])) for c in raw)


def synthetic_items(data_dir: Path, split: str = "eval") -> list[EvalItem]:
    items = []
    for index, record in enumerate(_read_jsonl(data_dir / f"{split}.jsonl")):
        system, user, assistant = record["messages"]
        alternatives = tuple(
            tuple(PlannedCall(c["name"], dict(c["arguments"])) for c in plan)
            for plan in record["meta"].get("also_accept", ())
        )
        expected = _calls(assistant["tool_calls"])
        items.append(EvalItem(index, system["content"], user["content"], expected, record["meta"], alternatives))
    return items


def public_items(records: Sequence[dict[str, Any]], system: str) -> list[EvalItem]:
    return [
        EvalItem(i, system, str(r["question"]), None, {"query_id": r.get("query_id")}) for i, r in enumerate(records)
    ]


def redact_endpoint(url: str) -> str:
    """사용자 정보·쿼리 문자열을 지운 엔드포인트(키는 기록하지 않는다)."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    netloc = f"{host}:{parts.port}" if parts.port else host
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


def _git_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _sample_row(by_criterion: dict[str, Any]) -> dict[str, Any]:
    """문항 한 줄. 판정은 기준별(strict·lenient)로 남긴다. predicted는 파싱한 호출 전부(출처는 parse_source)."""
    as_json = lambda calls: [{"name": c.name, "arguments": c.arguments} for c in calls]
    s = by_criterion["lenient"]
    return {
        "index": s.item.index,
        "question": s.item.question,
        "meta": s.item.meta,
        "expected": as_json(s.item.expected) if s.item.expected is not None else None,
        "also_accept": [as_json(plan) for plan in s.item.alternatives],
        "predicted": as_json(s.prediction.calls),
        "parse_source": s.prediction.parse_source,
        "error": s.prediction.error,
        "schema_errors": list(s.schema_errors),
        "arg_mismatch": {name: list(c.arg_mismatch) for name, c in by_criterion.items()},
        **{
            flag: {name: getattr(c, flag) for name, c in by_criterion.items()}
            for flag in ("tool_match", "args_exact", "schema_valid")
        },
        "latency_s": round(s.prediction.latency_s, 3),
    }


def _result(rows: Sequence[dict[str, Any]], meta: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": _git_commit(),
        **meta,
        "normalization": {"version": normalize.VERSION, "rules": list(normalize.RULES)},
        "criteria": {"primary": PRIMARY, **CRITERIA_TEXT},
        "metrics": {name: aggregate([row[name] for row in rows]) for name in CRITERIA},
        "samples": [_sample_row(row) for row in rows],
    }


def run(
    items: Sequence[EvalItem],
    client: PlanClient,
    tools: Sequence[dict[str, Any]],
    normalizer: Normalizer,
    *,
    meta: dict[str, Any],
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """meta: label·model·endpoint·temperature·prompt_version·seed·dataset 등 run 설명(그대로 기록)."""
    rows: list[dict[str, Any]] = []
    for done, item in enumerate(items, start=1):
        prediction = client.plan(item.system, item.question, tools)
        rows.append({name: score(item, prediction, normalizer, name) for name in CRITERIA})
        if progress:
            progress(done, len(items))
    return _result(rows, meta)


_RESULT_KEYS = {"schema", "created_at", "git_commit", "normalization", "criteria", "metrics", "samples", "rescored"}


def rescore(
    previous: dict[str, Any], normalizer: Normalizer, relabel: Sequence[EvalItem] | None = None
) -> dict[str, Any]:
    """저장된 run의 예측을 모델 재호출 없이 지금 정규화·채점 규칙으로 다시 채점한다.

    relabel: 지금 생성기 출력의 문항. 주면 질문 문장으로 맞춰 정답(expected·also_accept)을 바꾼다.
    """
    by_question = {item.question: item for item in relabel or ()}
    rows = []
    for sample in previous["samples"]:
        if relabel is not None and sample["question"] not in by_question:
            raise ValueError(f"새 정답에 없는 문항: index {sample['index']}")
        plans = lambda raw: tuple(PlannedCall(c["name"], dict(c["arguments"])) for c in raw)
        expected = None if sample["expected"] is None else plans(sample["expected"])
        item = EvalItem(
            sample["index"],
            "",
            sample["question"],
            expected,
            sample["meta"],
            tuple(plans(p) for p in sample.get("also_accept", ())),
        )
        if relabel is not None:
            new = by_question[sample["question"]]
            item = EvalItem(item.index, "", item.question, new.expected, new.meta, new.alternatives)
        prediction = Prediction(
            plans(sample["predicted"]), sample["latency_s"], sample["parse_source"], sample["error"]
        )
        rows.append({name: score(item, prediction, normalizer, name) for name in CRITERIA})
    meta = {k: v for k, v in previous.items() if k not in _RESULT_KEYS}
    rescored = {
        "from_schema": previous["schema"],
        "from_created_at": previous["created_at"],
        "from_git_commit": previous["git_commit"],
        "from_normalization": previous["normalization"]["version"],
        "relabeled": relabel is not None,
    }
    result = _result(rows, meta)
    for name, metrics in result["metrics"].items():  # 예측이 같으니 응답시간은 원래 값(문항 값은 반올림돼 저장됨)
        if "latency" in previous["metrics"].get(name, {}):
            metrics["latency"] = previous["metrics"][name]["latency"]
    return {**result, "rescored": rescored}
