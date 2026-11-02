"""문서(스크랩·운영보고서) 만들기와 응답 모양. 입출력 없는 순수 함수만 둔다(라우터는 routes_documents.py).

문서 ID 는 화면에 `doc_<숫자>`로 보인다. 숫자는 app.documents.id 다.
검증 서명 = 본문(body) JSON(키 정렬·공백 없음)의 SHA-256 앞 8자리(명세 3-4 D2 꼬리 줄).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from watt_data.report import AlertSnapshot

from . import ref_context
from .basis import question_scope
from .documents import NewDocument, StoredDocument
from .history import StoredRecord
from .users import User

TITLE_MAX = 120
AUTO_AUTHOR = "WATT AGENT"  # 자동 보고서 작성자 이름(app_schema.sql author_name 주석)
_DOC_ID = re.compile(r"^doc_([1-9][0-9]{0,17})$")


def doc_id(number: int) -> str:
    return f"doc_{number}"


def parse_doc_id(value: str) -> int | None:
    match = _DOC_ID.match(value)
    return int(match.group(1)) if match else None


def signature(body: Mapping[str, Any]) -> str:
    text = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def _title(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= TITLE_MAX else text[: TITLE_MAX - 1] + "…"


def question_scrap(row: StoredRecord, user: User, data_basis: dict[str, Any]) -> NewDocument | None:
    """질문 결과 1건 → 스크랩. 답이 없는 결과(차단·실패)는 None(만들지 않고 건너뛴다)."""
    if row.answer is None:
        return None
    meta = row.answer.get("meta") or {}
    body = dict(row.answer)
    return NewDocument(
        category="question",
        format="scrap",
        title=_title(row.question),
        author_user_id=user.id,
        author_name=user.name,
        author_team=user.team,
        data_basis={"data_basis": data_basis, "data_scope": question_scope()},
        source={"type": "queries", "query_ids": [row.query_id]},
        body=body,
        footer={
            "report_no": None,
            "signature": signature(body),
            "model": meta.get("model"),
            "prompt_version": meta.get("prompt_version"),
            "query_ids": [row.query_id],
            "validation": row.answer.get("validation"),
        },
        ref_docs=row.ref_docs,
    )


def alarm_scrap(detail: Mapping[str, Any], load_id: str, user: User, data_basis: dict[str, Any]) -> NewDocument:
    """알림 상세(데이터 쪽 get_alert_detail 결과) → 스크랩. 알림 ID 는 적재·세대 안에서만 같아서 load_id 를 같이 남긴다."""
    body = dict(detail)
    facility = body.get("facility") or {}
    period = body.get("period") or {}
    span = f"{period.get('start')}~{period.get('end')}" if period.get("start") else ""
    title = " · ".join(p for p in (body.get("type_label"), facility.get("name"), span) if p)
    data_scope = {"source": "db", "cap_applied": True, "data_until": data_basis.get("public_until"),
                  "load_id": load_id, "replay_generation": None}  # fmt: skip
    return NewDocument(
        category="alarm",
        format="scrap",
        title=_title(title or str(body.get("alert_id"))),
        author_user_id=user.id,
        author_name=user.name,
        author_team=user.team,
        data_basis={"data_basis": data_basis, "data_scope": data_scope},
        source={"type": "alarm", "alarm_id": body.get("alert_id"), "load_id": load_id, "replay_generation": None},
        body=body,
        footer={
            "report_no": None,
            "signature": signature(body),
            "model": None,
            "prompt_version": None,
            "query_ids": [],
        },  # fmt: skip
    )


def _author(doc: StoredDocument) -> dict[str, Any]:
    return {"name": doc.author_name, "team": doc.author_team}


# 목록에서 상세와 같은 answer_scope 를 source 만으로 만들 수 있는 종류. 질문(이력 조회)·알림(본문)은 목록에서 null
LIST_SCOPE_CATEGORIES = ("report", "smp", "efos")


def list_item(doc: StoredDocument, user: User) -> dict[str, Any]:
    scope = ref_context.from_document(doc) if doc.category in LIST_SCOPE_CATEGORIES else None
    return {
        "id": doc_id(doc.id),
        "category": doc.category,
        "format": doc.format,
        "report_kind": doc.report_kind,
        "title": doc.title,
        "author": _author(doc),
        "is_auto": doc.is_auto,
        "can_delete": can_delete(doc, user),
        "created_at": doc.created_at.isoformat(),
        "data_basis": (doc.data_basis or {}).get("data_basis"),
        "answer_scope": ref_context.scope_of(scope) if scope is not None else None,
    }


def can_delete(doc: StoredDocument, user: User) -> bool:
    return not doc.is_auto and user.id is not None and doc.author_user_id == user.id


def ref_status(ref: Mapping[str, Any], titles: Mapping[int, tuple[str, bool]]) -> dict[str, Any]:
    """선택 문서(참고자료) 1건에 원본 제목과 상태(ok·deleted)를 붙인다. 보고서·스크랩만 채우고 나머지는 null."""
    number = parse_doc_id(str(ref.get("id") or "")) if ref.get("type") in ("report", "scrap") else None
    if number is None or number not in titles:
        return dict(ref) | {"title": ref.get("title"), "status": ref.get("status")}
    title, deleted = titles[number]
    return dict(ref) | {"title": title, "status": "deleted" if deleted else "ok"}


def ref_doc_numbers(refs: list[Mapping[str, Any]] | None) -> list[int]:
    numbers = [parse_doc_id(str(r.get("id") or "")) for r in refs or [] if r.get("type") in ("report", "scrap")]
    return [n for n in numbers if n is not None]


def detail(
    doc: StoredDocument,
    user: User,
    titles: Mapping[int, tuple[str, bool]],
    scopes: Sequence[Mapping[str, Any] | None] = (),
) -> dict[str, Any]:
    """문서 1건. scopes = 질문 문서의 source.query_ids 마다 저장된 질의 조건(설비를 거기서 읽는다)."""
    saved = doc.data_basis or {}
    return list_item(doc, user) | {
        "data_basis": saved.get("data_basis"),
        "data_scope": saved.get("data_scope"),
        "source": doc.source,
        "references": [ref_status(r, titles) for r in doc.ref_docs or []],
        "footer": doc.footer,
        "body": doc.body,
        "answer_scope": ref_context.scope_of(ref_context.from_document(doc, scopes)),
    }


def report_document(body: Mapping[str, Any], alerts: AlertSnapshot, user: User | None, data_basis: dict[str, Any],
                    attempt_id: str) -> NewDocument:  # fmt: skip
    """운영보고서 본문(계약 v1.0, data build_report_body) → 문서. 설비·기간은 source 에도 둔다(상세의 answer_scope).
    user 가 None 이면 자동 보고서(WATT AGENT, report-backfill): 모두에게 보이고 지울 수 없다."""
    basis, period = body["basis"], body["period"]
    # 숫자는 제공 파일을 종료일로 잘라 계산(data), 알림은 리플레이 뷰 또는 서비스 적재
    data_scope = {"source": "replay" if alerts.source == "replay" else "files", "cap_applied": True,
                  "data_until": basis["data_until"], "load_id": alerts.load_id,
                  "replay_generation": alerts.replay_generation}  # fmt: skip
    return NewDocument(
        category="report",
        format="report",
        report_kind=body["kind"],
        title=_title(body["title"]),
        author_user_id=user.id if user else None,
        author_name=user.name if user else AUTO_AUTHOR,
        author_team=user.team if user else None,
        is_auto=user is None,
        data_basis={"data_basis": data_basis, "data_scope": data_scope},
        source={
            "type": "report",
            "report_key": basis["report_key"],
            "report_kind": body["kind"],
            "facility_ids": list(body["facilities"]["ids"]),
            "start": period["start"],
            "end": period["end"],
            "sections": list(body["sections"]["included"]),
            "mode": basis["mode"],
            "alert_source": alerts.source,
            "load_id": alerts.load_id,
            "replay_generation": alerts.replay_generation,
        },
        body=dict(body),
        footer={
            "report_no": None,
            "signature": signature(body),
            "model": None,
            "prompt_version": None,
            "query_ids": [],
            "attempt_id": attempt_id,
            "versions": basis["versions"],
        },
    )
