"""합성 학습 데이터(도구 계획 파인튜닝)와 공개 질문의 겹침 검사. 공개 질문은 평가 전용이며 학습 데이터에 들어가면 안 된다.

`leakage.py`가 소스 코드(템플릿 포함)를 검사한다면, 이 모듈은 생성된 질의 문장 자체를 검사한다.
- exact: 공개 질문 원문과 같은 문장
- normalized: 공백·문장부호를 지우면 같은 문장
- similar: 문자열 유사도(difflib)가 임계값에 닿은 문장
- query_id: 공개 질문 ID가 문장에 들어 있음
결과는 공개 질문 원문을 담지 않는다(인덱스·유사도만).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from difflib import SequenceMatcher
from typing import Any

DEFAULT_SIMILARITY = 0.8
_NON_WORD = re.compile(r"[\W_]+", re.UNICODE)


def _normalize(text: str) -> str:
    return _NON_WORD.sub("", text).casefold()


def too_close_filter(
    records: Iterable[Mapping[str, Any]], threshold: float = DEFAULT_SIMILARITY
) -> Callable[[str], bool]:
    """생성 단계 오염 제거용: 공개 질문과 같거나(정규화 포함) 유사도가 threshold에 닿으면 True.

    공개 질문은 버릴 후보를 고르는 데만 쓴다(학습 문장을 공개 질문에 맞춰 만들지 않는다)."""
    public = [(str(r.get("query_id", "")), str(r.get("question", ""))) for r in records]
    normalized_public = [_normalize(q) for _, q in public]

    def is_close(question: str) -> bool:
        normalized = _normalize(question)
        for (query_id, _), public_norm in zip(public, normalized_public, strict=True):
            if normalized == public_norm or (query_id and query_id in question):
                return True
            if SequenceMatcher(None, normalized, public_norm, autojunk=False).ratio() >= threshold:
                return True
        return False

    return is_close


def audit_synthetic_questions(
    questions: Iterable[str], records: Iterable[Mapping[str, Any]], threshold: float = DEFAULT_SIMILARITY
) -> dict[str, Any]:
    public = [(str(r.get("query_id", "")), str(r.get("question", ""))) for r in records]
    normalized_public = [_normalize(q) for _, q in public]
    findings: list[dict[str, Any]] = []
    max_similarity = 0.0
    checked = 0
    for index, question in enumerate(questions):
        checked += 1
        normalized = _normalize(question)
        for public_index, ((query_id, original), public_norm) in enumerate(zip(public, normalized_public, strict=True)):
            ratio = SequenceMatcher(None, normalized, public_norm, autojunk=False).ratio()
            max_similarity = max(max_similarity, ratio)
            kind = None
            if question == original:
                kind = "exact"
            elif normalized and normalized == public_norm:
                kind = "normalized"
            elif query_id and query_id in question:
                kind = "query_id"
            elif ratio >= threshold:
                kind = "similar"
            if kind:
                findings.append({"index": index, "public_index": public_index, "kind": kind})
    return {
        "checked_questions": checked,
        "public_questions": len(public),
        "threshold": threshold,
        "max_similarity": round(max_similarity, 4),
        "findings": findings,
        "passed": not findings,
    }
