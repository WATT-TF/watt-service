"""선택 문서(참고자료)를 ai가 읽을 수 있는 조건(설비·기간)으로 푼다. 입출력 없는 순수 함수만 둔다.

core 는 문서 ID 로 내용을 읽지 못한다. `[참고] 스크랩 doc_3`만 넘기면 설비·기간이 없어 답하지 못하므로
(11/01 실측: not_implemented), 원본에서 설비·기간을 꺼내 `[참고] … · 설비 … · 기간 …` 한 줄로 넘긴다.
원본 제목(이전 질문)과 알림 유형 이름("발전량 0 기록" 등)은 넘기지 않는다: 그 안의 단어가 새 질문의 지표를
덮어쓸 수 있다. 알림은 대신 지표 이름 "발전량"을 붙이되(`알림 발전량`), **질문이 발전량이 아닌 지표를 쓰면 붙이지 않는다.**
- 붙이는 이유(11/01 실측, 질문 5개·알림 유형 5종): 유형 이름을 넣으면 확장 계획기(Mistral)가 데이터 밖 항목으로 보고
  거부했고, 아무것도 안 붙이면 "왜 떨어졌는지"처럼 지표 없이 물은 질문을 규칙 해석기가 못 읽어 not_implemented 였다.
  11/02 Mistral 재측정: "발전량이 왜 떨어졌는지"도 줄에 "발전량"이 없으면 refuse(item_not_in_data)로 갔다.
- 다른 지표면 빼는 이유: 규칙 해석기는 지표 표를 앞에서부터 고르고 발전량이 첫 줄이라, 줄의 "발전량"이
  "이용률"·"추정 정산액" 같은 질문의 지표를 덮어써 다른 수치를 answered 로 냈다(11/02 어채은 재검토, 실제 알림 39건).
지표 판정은 규칙 해석기와 같은 표(`watt_ai.core.planning.rules.METRICS`)·같은 방식(앞에서부터 처음 맞는 값)으로 한다.

설비는 질문할 때 고른 조건(qa_history.scope)을 먼저 쓴다. 조건에서 설비를 고르지 않았으면(빈 목록) figures 로 정한다:
빈 목록은 "고르지 않음"이지 "전체로 계산함"이 아니다(규칙 해석기는 글에 쓴 설비로 계산한다). figures 의 `ALL`은 "설비 2기 이상"과
"설비와 무관한 값(기상 등)"이 같은 표기라 목록을 되살릴 수 없다. 그때는 설비를 모름(None)으로 두고,
전체 설비(빈 목록)와 구분한다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from watt_ai.core.planning.rules import METRICS

from .documents import StoredDocument

ALL = "ALL"


@dataclass(frozen=True)
class RefContext:
    label: str  # 예: "알림 발전량", "알림", "스크랩", "보고서"
    facility_ids: tuple[str, ...] | None = ()  # () = 전체 설비, None = 다룬 설비를 모름
    start: str | None = None  # YYYY-MM-DD
    end: str | None = None

    @property
    def facilities_known(self) -> bool:
        return self.facility_ids is not None


def line(ctx: RefContext) -> str:
    parts = [ctx.label]
    if ctx.facility_ids:
        parts.append(f"설비 {', '.join(ctx.facility_ids)}")
    if ctx.start and ctx.end:
        parts.append(f"기간 {ctx.start}~{ctx.end}")
    return " · ".join(parts)


ALERT_METRIC = "발전량"  # 알림 참고 줄에 붙이는 지표 이름(유형 이름 대신, 모듈 설명)
_ALERT_METRIC_KEY = "generation"  # METRICS 에서 ALERT_METRIC 의 값


def question_metric(question: str) -> str | None:
    """질문이 쓴 지표(METRICS 값). 규칙 해석기와 같은 표·같은 방식(NFKC, 대소문자 무시, 앞에서부터 처음 맞는 값)."""
    text = unicodedata.normalize("NFKC", question)
    return next((value for value, pattern in METRICS if re.search(pattern, text, re.I)), None)


def from_alert(detail: Mapping[str, Any], question: str = "", label: str = "알림") -> RefContext:
    """알림 상세(데이터 쪽 get_alert_detail 결과): facility.id 와 period. 유형 이름은 넣지 않고,
    질문이 발전량이 아닌 지표를 쓰지 않았으면 지표 이름 "발전량"을 붙인다(모듈 설명)."""
    facility = detail.get("facility") or {}
    period = detail.get("period") or {}
    ids = (facility["id"],) if facility.get("id") else ()
    other = question_metric(question) not in (None, _ALERT_METRIC_KEY)
    return RefContext(label if other else f"{label} {ALERT_METRIC}", ids, period.get("start"), period.get("end"))


def _from_figures(figures: Sequence[Mapping[str, Any]], label: str) -> RefContext:
    """06 답의 figures: 기간은 가장 이른 시작~가장 늦은 끝. 설비는 등장 순서대로 모으되,
    `ALL`이 있거나 figures 가 없으면 모름(None). 설비 표기가 하나도 없으면 설비를 좁히지 않은 답(전체)."""
    starts = [f["period_start"] for f in figures if f.get("period_start")]
    ends = [f["period_end"] for f in figures if f.get("period_end")]
    ids: tuple[str, ...] | None = tuple(dict.fromkeys(f["facility_id"] for f in figures if f.get("facility_id")))
    if not figures or ALL in (ids or ()):
        ids = None
    return RefContext(label, ids, min(starts) if starts else None, max(ends) if ends else None)


def _with_scopes(ctx: RefContext, scopes: Sequence[Mapping[str, Any] | None]) -> RefContext:
    """질문할 때 고른 조건(qa_history.scope)으로 설비를 채운다. 조건 없이 물은 질의가 하나라도 있거나 조건에서 설비를
    고르지 않은(빈 목록) 질의가 있으면 설비는 figures 판단(설비·전체·모름) 그대로다. 기간은 figures 에 없을 때만 조건의 기간을 쓴다."""
    if not scopes or any(s is None for s in scopes):
        return ctx
    lists = [list(s.get("facility_ids") or []) for s in scopes if s is not None]
    if any(not chosen for chosen in lists):
        ids = ctx.facility_ids
    else:
        ids = tuple(dict.fromkeys(f for chosen in lists for f in chosen))
    periods = [s["period"] for s in scopes if s is not None and s.get("period")]
    if (ctx.start and ctx.end) or not periods:
        return replace(ctx, facility_ids=ids)
    return replace(ctx, facility_ids=ids, start=min(p["start"] for p in periods), end=max(p["end"] for p in periods))


def scope_of(ctx: RefContext) -> dict[str, Any]:
    """화면에 보일 대상 범위 { facility_ids, period }. 설비를 모르면 facility_ids, 기간을 모르면 period 가 null."""
    period = {"start": ctx.start, "end": ctx.end} if ctx.start and ctx.end else None
    ids = list(ctx.facility_ids) if ctx.facility_ids is not None else None
    return {"facility_ids": ids, "period": period}


def answer_scope(answer: Mapping[str, Any] | None, scope: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    """06 답이 다룬 설비·기간. 질문할 때 고른 조건(scope)이 있으면 설비는 그것을 쓰고, 없으면 figures 에서 뽑는다."""
    if answer is None:
        return None
    ctx = _from_figures(answer.get("figures") or [], "")
    return scope_of(_with_scopes(ctx, [scope]) if scope is not None else ctx)


def from_document(
    doc: StoredDocument, scopes: Iterable[Mapping[str, Any] | None] = (), question: str = ""
) -> RefContext:
    """원본 문서 → 조건. scopes = 질문 문서의 source.query_ids 마다 저장된 질의 조건(없으면 None).
    question = 새 질문(알림 스크랩에 지표 이름을 붙일지 정한다, from_alert)."""
    label = "보고서" if doc.format == "report" else "스크랩"
    body, source = doc.body or {}, doc.source or {}
    if doc.category == "alarm" and body.get("alert_id"):
        return from_alert(body, question, f"{label}(알림)")
    if doc.category == "question":
        return _with_scopes(_from_figures(body.get("figures") or [], label), list(scopes))
    ids = tuple(source.get("facility_ids") or ())  # smp·efos 스크랩(그 화면 API 뒤): 조건이 source 에 있다
    return RefContext(label, ids, source.get("start"), source.get("end"))


def query_ids(doc: StoredDocument) -> list[str]:
    """질문 문서가 가리키는 질의 ID(source.query_ids). 질문 문서가 아니면 빈 목록."""
    if doc.category != "question":
        return []
    return [str(q) for q in (doc.source or {}).get("query_ids") or []]
