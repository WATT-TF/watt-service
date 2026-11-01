"""선택 문서(참고자료)를 ai가 읽을 수 있는 조건(설비·기간)으로 푼다. 입출력 없는 순수 함수만 둔다.

core 는 문서 ID 로 내용을 읽지 못한다. `[참고] 스크랩 doc_3`만 넘기면 설비·기간이 없어 답하지 못하므로
(11/01 실측: not_implemented), 원본에서 설비·기간을 꺼내 `[참고] … · 설비 … · 기간 …` 한 줄로 넘긴다.
원본 제목(이전 질문)은 넘기지 않는다: 그 안의 지표 이름이 새 질문의 지표를 덮어쓸 수 있다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .documents import StoredDocument


@dataclass(frozen=True)
class RefContext:
    label: str  # 예: "알림 발전량 0 기록", "스크랩", "보고서"
    facility_ids: tuple[str, ...] = ()
    start: str | None = None  # YYYY-MM-DD
    end: str | None = None


def line(ctx: RefContext) -> str:
    parts = [ctx.label]
    if ctx.facility_ids:
        parts.append(f"설비 {', '.join(ctx.facility_ids)}")
    if ctx.start and ctx.end:
        parts.append(f"기간 {ctx.start}~{ctx.end}")
    return " · ".join(parts)


def from_alert(detail: Mapping[str, Any], label: str = "알림") -> RefContext:
    """알림 상세(데이터 쪽 get_alert_detail 결과): facility.id 와 period."""
    facility = detail.get("facility") or {}
    period = detail.get("period") or {}
    type_label = detail.get("type_label")
    ids = (facility["id"],) if facility.get("id") else ()
    return RefContext(f"{label} {type_label}" if type_label else label, ids, period.get("start"), period.get("end"))


def _from_figures(figures: Iterable[Mapping[str, Any]], label: str) -> RefContext:
    """06 답의 figures: 설비는 등장 순서대로(ALL·없음 제외), 기간은 가장 이른 시작~가장 늦은 끝."""
    ids = dict.fromkeys(f["facility_id"] for f in figures if f.get("facility_id") not in (None, "ALL"))
    starts = [f["period_start"] for f in figures if f.get("period_start")]
    ends = [f["period_end"] for f in figures if f.get("period_end")]
    return RefContext(label, tuple(ids), min(starts) if starts else None, max(ends) if ends else None)


def scope_of(ctx: RefContext) -> dict[str, Any]:
    """화면에 보일 대상 범위 { facility_ids, period }. 기간을 모르면 period 는 null."""
    period = {"start": ctx.start, "end": ctx.end} if ctx.start and ctx.end else None
    return {"facility_ids": list(ctx.facility_ids), "period": period}


def answer_scope(answer: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """06 답이 다룬 설비·기간(figures 기준). 화면이 숫자를 직접 뽑지 않게 be 가 내려 준다."""
    if answer is None:
        return None
    return scope_of(_from_figures(answer.get("figures") or [], ""))


def from_document(doc: StoredDocument) -> RefContext:
    label = "보고서" if doc.format == "report" else "스크랩"
    body, source = doc.body or {}, doc.source or {}
    if doc.category == "alarm" and body.get("alert_id"):
        return from_alert(body, f"{label}(알림)")
    if doc.category == "question":
        return _from_figures(body.get("figures") or [], label)
    ids = tuple(source.get("facility_ids") or ())  # smp·efos 스크랩(그 화면 API 뒤): 조건이 source 에 있다
    return RefContext(label, ids, source.get("start"), source.get("end"))
