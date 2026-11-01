"""질문하기(Q1·Q2·Q3)의 입력 검사·ai에 넘길 문장·응답 조립. 입출력 없는 순수 함수만 둔다(라우터는 routes_queries.py).

설비·기간·선택 문서를 ai에 따로 넘기는 방법은 아직 정해지지 않았다(강건재·이주영). 그 전에는 조건을 질문 앞에
문장으로 붙여 넘기고, 이력의 question 에는 사용자가 쓴 질문만 남긴다(조건은 scope·ref_docs 열에).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from .basis import DATA_START, PUBLIC_UNTIL, question_scope
from .doc_builders import ref_status
from .history import StoredRecord
from .ref_context import RefContext, answer_scope, line

MAX_REFERENCES = 3
# AgentFailure 코드 → 결과 상태. 검증을 통과하지 못한 답은 '답변 차단', 나머지는 '시스템 오류'.
# core 의 차단 코드가 정해지면(명세 N4) 이 표만 고친다
STATE_BY_ERROR = {"schema_invalid": "blocked"}

RefType = Literal["report", "scrap", "alarm", "smp", "efos"]


class Period(BaseModel):
    start: date
    end: date


class QueryScope(BaseModel):
    facility_ids: list[str] = Field(default_factory=list, max_length=20, description="비우면 전체 설비")
    period: Period | None = None


class Reference(BaseModel):
    """선택 문서. report·scrap 은 id(doc_…), alarm 은 id(알림 ID), smp 는 smp_kind·start·end, efos 는 start·end."""

    type: RefType
    id: str | None = Field(default=None, max_length=128)
    smp_kind: str | None = Field(default=None, max_length=32)
    facility_ids: list[str] | None = Field(default=None, max_length=20)
    start: date | None = None
    end: date | None = None


class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4096, description="자연어 질의")
    scope: QueryScope | None = Field(default=None, description="상세 검색(d_search)의 설비·기간")
    references: list[Reference] | None = Field(default=None, description="선택 문서(최대 3건). scope 와 함께 못 씀")


@dataclass(frozen=True)
class QueryInputError(Exception):
    status: int
    code: str
    message: str


def _check_period(start: date | None, end: date | None, what: str) -> None:
    if start is None or end is None:
        raise QueryInputError(422, "bad_request", f"{what}: start·end 가 필요합니다")
    if start > end:
        raise QueryInputError(422, "bad_request", f"{what}: start 가 end 보다 뒤입니다")
    if end > PUBLIC_UNTIL:
        raise QueryInputError(422, "out_of_range", f"{what}: 공개 상한({PUBLIC_UNTIL.isoformat()}) 뒤 기간입니다")
    if start < DATA_START:
        raise QueryInputError(422, "out_of_range", f"{what}: 제공 데이터 시작({DATA_START.isoformat()}) 전 기간입니다")


def validate(body: QueryRequest) -> None:
    refs = body.references or []
    if len(refs) > MAX_REFERENCES:
        raise QueryInputError(422, "too_many_references", f"선택 문서는 최대 {MAX_REFERENCES}건입니다")
    if refs and body.scope is not None:
        raise QueryInputError(422, "bad_request", "scope 와 references 는 함께 보낼 수 없습니다")
    if body.scope is not None and body.scope.period is not None:
        _check_period(body.scope.period.start, body.scope.period.end, "scope.period")
    for n, ref in enumerate(refs, 1):
        if ref.type in ("report", "scrap", "alarm") and not ref.id:
            raise QueryInputError(422, "bad_request", f"references[{n}]: {ref.type} 에는 id 가 필요합니다")
        if ref.type == "smp" and not ref.smp_kind:
            raise QueryInputError(422, "bad_request", f"references[{n}]: smp 에는 smp_kind 가 필요합니다")
        if ref.type in ("smp", "efos"):
            _check_period(ref.start, ref.end, f"references[{n}]")


def check_contexts(contexts: Mapping[int, RefContext]) -> None:
    """설비를 모르는 참고 문서는 넘기지 않는다. 설비 없이 넘기면 ai 가 전체 설비로 계산해 다른 범위의 숫자가 나온다."""
    unknown = [n + 1 for n, ctx in sorted(contexts.items()) if not ctx.facilities_known]
    if unknown:
        raise QueryInputError(
            422,
            "reference_scope_unknown",
            f"references[{unknown[0]}]: 이 문서가 다룬 설비를 알 수 없어 참고로 쓸 수 없습니다. "
            "조건에서 설비를 선택해 다시 질문해 주세요",
        )


def _span(start: date | None, end: date | None) -> str:
    return f"{start.isoformat()}~{end.isoformat()}" if start and end else ""


def _describe(ref: Reference) -> str:
    facilities = f"설비 {', '.join(ref.facility_ids)} · " if ref.facility_ids else ""
    match ref.type:
        case "alarm":
            return f"알림 {ref.id}"
        case "smp":
            return f"SMP({ref.smp_kind}) · 기간 {_span(ref.start, ref.end)}"
        case "efos":
            return f"발전 현황 · {facilities}기간 {_span(ref.start, ref.end)}"
        case _:
            return f"{'보고서' if ref.type == 'report' else '스크랩'} {ref.id}"


def agent_question(body: QueryRequest, contexts: Mapping[int, RefContext] | None = None) -> str:
    """ai 에 넘길 문장: 조건·선택 문서를 한 줄씩 질문 앞에 붙인다.

    contexts(references 순번 → 원본에서 꺼낸 설비·기간)가 있으면 그 줄로 쓴다(ref_context.py). 없으면 ID 만 쓴다."""
    lines = []
    if body.scope is not None:
        parts = [f"설비 {', '.join(body.scope.facility_ids)}" if body.scope.facility_ids else "설비 전체"]
        if body.scope.period is not None:
            parts.append(f"기간 {_span(body.scope.period.start, body.scope.period.end)}")
        lines.append(f"[조건] {' · '.join(parts)}")
    contexts = contexts or {}
    for n, ref in enumerate(body.references or []):
        lines.append(f"[참고] {line(contexts[n]) if n in contexts else _describe(ref)}")
    return "\n".join([*lines, body.question])


def scope_json(body: QueryRequest) -> dict[str, Any] | None:
    return body.scope.model_dump(mode="json") if body.scope is not None else None


def refs_json(body: QueryRequest) -> list[dict[str, Any]] | None:
    if not body.references:
        return None
    return [ref.model_dump(mode="json", exclude_none=True) for ref in body.references]


def state_of(row: StoredRecord) -> str:
    if row.error_code is None:
        return "done"
    return STATE_BY_ERROR.get(row.error_code, "failed")


def user_answer(answer: Mapping[str, Any], question: str) -> dict[str, Any]:
    """06 답의 question 을 사용자가 쓴 원문으로 돌린다. ai 에는 조건·참고 줄을 붙여 넘겨서 core 가 그 문장을 답에 넣는다.
    화면(스크랩 제목 등)은 원문을 보여야 한다. 넘긴 문장 그대로는 run_log.agent_question 에 남는다."""
    if "question" not in answer or answer["question"] == question:
        return dict(answer)
    return {**answer, "question": question}


def result(row: StoredRecord, titles: Mapping[int, tuple[str, bool]] | None = None) -> dict[str, Any]:
    """Q1·Q2 응답. titles(문서 id → 제목, 지워졌나)로 선택 문서의 title·status 를 채운다. 알림 등은 null."""
    state = state_of(row)
    message = row.error_message or ""
    return {
        "query_id": row.query_id,
        "history_id": row.id,
        "state": state,
        "elapsed_ms": row.elapsed_ms,
        "question": row.question,
        "scope": row.scope,
        "references": [ref_status(ref, titles or {}) for ref in row.ref_docs or []],
        "answer": row.answer if state == "done" else None,
        "blocked": {"retry_count": None, "reason": message, "rule_errors": []} if state == "blocked" else None,
        "error": {"error_code": row.error_code, "message": message} if state == "failed" else None,
        "document_ids": list(row.document_ids),
        "data_scope": question_scope(),
        "answer_scope": answer_scope(row.answer, row.scope) if state == "done" else None,
    }


def recent_item(row: StoredRecord) -> dict[str, Any]:
    return {
        "query_id": row.query_id,
        "question": row.question,
        "answer_summary": row.answer_summary,
        "state": state_of(row),
        "status": row.status,
        "created_at": row.created_at.isoformat(),
    }
