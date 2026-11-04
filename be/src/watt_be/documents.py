"""문서(스크랩·보고서) 저장소(DB app.documents). 표 정의는 infra/db/app_schema.sql.

문서는 완성한 뒤 한 번에 넣고 고치지 않는다. 지우기는 deleted_at 표시만 한다.
DB 권한은 deleted_at 열 수정만 허용하고 행은 가리지 않으므로, "본인 문서만·자동 보고서 제외"는 여기 delete 가 막는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal, Protocol

from .db import connect
from .settings import DBSettings

Scope = Literal["mine", "team", "all"]


@dataclass(frozen=True)
class NewDocument:
    category: str  # question | efos | alarm | smp | report
    format: str  # scrap | report
    title: str
    author_user_id: int | None  # None = 자동 보고서
    author_name: str
    author_team: str | None
    data_basis: dict[str, Any]  # {data_basis, data_scope}
    source: dict[str, Any]
    body: dict[str, Any]
    footer: dict[str, Any] | None = None
    ref_docs: list[dict[str, Any]] | None = None
    report_kind: str | None = None
    is_auto: bool = False


@dataclass(frozen=True)
class StoredDocument:
    id: int
    category: str
    format: str
    report_kind: str | None
    title: str
    author_user_id: int | None
    author_name: str
    author_team: str | None
    is_auto: bool
    created_at: datetime
    data_basis: dict[str, Any] | None = None
    source: dict[str, Any] | None = None
    ref_docs: list[dict[str, Any]] | None = None
    body: dict[str, Any] | None = None
    footer: dict[str, Any] | None = None


@dataclass(frozen=True)
class DocumentFilter:
    user_id: int | None
    team: str | None
    scope: Scope = "mine"
    categories: tuple[str, ...] = ()
    formats: tuple[str, ...] = ()
    report_kinds: tuple[str, ...] = ()  # weekly | monthly (보고서만 걸린다)
    start: date | None = None  # 생성일(KST) 범위
    end: date | None = None
    q: str | None = None  # 제목 검색
    page: int = 1
    size: int = 10


@dataclass(frozen=True)
class DocumentPage:
    items: list[StoredDocument]
    total: int  # 조건에 맞는 수
    total_all: int  # 같은 범위(내 문서·팀 문서·전체 + 자동 보고서)에서 조건 없이 센 수


class DeleteForbidden(Exception):
    """남의 문서나 자동 보고서를 지우려 함."""

    def __init__(self, ids: list[int]) -> None:
        super().__init__(f"지울 수 없는 문서: {ids}")
        self.ids = ids


class DocumentStore(Protocol):
    def add(self, doc: NewDocument) -> int: ...

    def list(self, flt: DocumentFilter) -> DocumentPage: ...

    def get(self, doc_id: int) -> StoredDocument | None:
        """지우지 않은 문서 1건(본문 포함)."""
        ...

    def titles(self, doc_ids: list[int]) -> dict[int, tuple[str, bool]]:
        """문서 id → (제목, 지워졌나). 참고자료 표시용. 없는 id 는 빠진다."""
        ...

    def delete(self, doc_ids: list[int], user_id: int) -> int:
        """본인 문서만 삭제 표시. 하나라도 남의 문서·자동 보고서면 아무것도 바꾸지 않고 DeleteForbidden.
        없거나 이미 지운 id 는 세지 않는다. 반환: 새로 지운 수."""
        ...


_LIST_COLUMNS = (
    "id, category, format, report_kind, title, author_user_id, author_name, author_team, is_auto, created_at"
)
# 목록에서도 본문을 읽는 종류: 대상 기간(answer_scope)이 본문에 있다(ref_context.from_document). 보고서는 source 로 충분해 본문을 읽지 않는다
LIST_BODY_CATEGORIES = ("question", "alarm")
# 볼 수 있는 범위: 자동 보고서는 모두에게, 나머지는 [내 문서]·[팀 문서](작성 당시 소속이 내 소속과 같음)·전체(all, V0 공용 보관함)
_VISIBLE = (
    "deleted_at IS NULL AND (%(scope)s = 'all' OR is_auto OR author_user_id = %(me)s"
    " OR (%(scope)s = 'team' AND author_team = %(team)s))"
)


def _filters(flt: DocumentFilter) -> tuple[str, dict[str, Any]]:
    parts, params = [], {}
    if flt.categories:
        parts.append("category = ANY(%(categories)s)")
        params["categories"] = list(flt.categories)
    if flt.formats:
        parts.append("format = ANY(%(formats)s)")
        params["formats"] = list(flt.formats)
    if flt.report_kinds:
        parts.append("report_kind = ANY(%(report_kinds)s)")
        params["report_kinds"] = list(flt.report_kinds)
    if flt.start:
        parts.append("(created_at AT TIME ZONE 'Asia/Seoul')::date >= %(start)s")
        params["start"] = flt.start
    if flt.end:
        parts.append("(created_at AT TIME ZONE 'Asia/Seoul')::date <= %(end)s")
        params["end"] = flt.end
    if flt.q:
        parts.append("title ILIKE %(q)s ESCAPE '\\'")
        escaped = flt.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params["q"] = f"%{escaped}%"
    return "".join(f" AND {p}" for p in parts), params


def jsonb(value: Any):  # noqa: ANN202 — psycopg Jsonb(지연 import). report_store 도 쓴다
    from psycopg.types.json import Jsonb

    return Jsonb(value) if value is not None else None


# 자동 보고서 고유 키 유일 인덱스(documents_auto_report_key_uq, app_schema.sql)와 같은 식·조건
_AUTO_REPORT_CONFLICT = "ON CONFLICT ((source ->> 'report_key')) WHERE is_auto AND format = 'report' DO NOTHING"


def insert_document(conn, doc: NewDocument, *, skip_duplicate_auto: bool = False) -> int | None:  # noqa: ANN001
    """문서 1건 INSERT. 커밋은 호출 쪽이 정한다(보고서는 실행 기록과 한 트랜잭션, report_store.py).
    skip_duplicate_auto: 같은 고유 키의 자동 보고서가 이미 있으면 넣지 않고 None(동시 실행에도 안전)."""
    conflict = _AUTO_REPORT_CONFLICT if skip_duplicate_auto else ""
    row = conn.execute(
        f"""
        INSERT INTO app.documents (category, format, report_kind, title, author_user_id, author_name,
          author_team, is_auto, data_basis, source, ref_docs, body, footer)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) {conflict} RETURNING id
        """,  # noqa: S608 — conflict 는 위 상수 하나뿐
        (
            doc.category, doc.format, doc.report_kind, doc.title, doc.author_user_id, doc.author_name,
            doc.author_team, doc.is_auto, jsonb(doc.data_basis), jsonb(doc.source), jsonb(doc.ref_docs),
            jsonb(doc.body), jsonb(doc.footer),
        ),
    ).fetchone()  # fmt: skip
    return int(row[0]) if row else None


class PgDocumentStore:
    """watt_app 계정. 추가·조회와 deleted_at 수정만 할 수 있다(app_schema.sql)."""

    def __init__(self, db: DBSettings) -> None:
        self._db = db

    def add(self, doc: NewDocument) -> int:
        with connect(self._db) as conn:
            return int(insert_document(conn, doc))

    def list(self, flt: DocumentFilter) -> DocumentPage:
        where, params = _filters(flt)
        params |= {"me": flt.user_id, "team": flt.team, "scope": flt.scope}
        params |= {
            "limit": flt.size,
            "offset": (flt.page - 1) * flt.size,
            "body_categories": list(LIST_BODY_CATEGORIES),
        }
        base = f"FROM app.documents WHERE {_VISIBLE}"
        body = "NULL, CASE WHEN category = ANY(%(body_categories)s) THEN body END"  # ref_docs 자리는 비운다
        with connect(self._db) as conn:
            rows = conn.execute(
                f"SELECT {_LIST_COLUMNS}, data_basis, source, {body} {base}{where}"  # noqa: S608
                " ORDER BY created_at DESC, id DESC LIMIT %(limit)s OFFSET %(offset)s",
                params,
            ).fetchall()
            total = conn.execute(f"SELECT count(*) {base}{where}", params).fetchone()[0]  # noqa: S608
            total_all = conn.execute(f"SELECT count(*) {base}", params).fetchone()[0]  # noqa: S608
        return DocumentPage([StoredDocument(*r) for r in rows], int(total), int(total_all))

    def get(self, doc_id: int) -> StoredDocument | None:
        with connect(self._db) as conn:
            row = conn.execute(
                f"SELECT {_LIST_COLUMNS}, data_basis, source, ref_docs, body, footer"  # noqa: S608
                " FROM app.documents WHERE id = %s AND deleted_at IS NULL",
                (doc_id,),
            ).fetchone()
        return StoredDocument(*row) if row else None

    def titles(self, doc_ids: list[int]) -> dict[int, tuple[str, bool]]:
        if not doc_ids:
            return {}
        with connect(self._db) as conn:
            rows = conn.execute(
                "SELECT id, title, deleted_at IS NOT NULL FROM app.documents WHERE id = ANY(%s)", (doc_ids,)
            ).fetchall()
        return {int(r[0]): (r[1], bool(r[2])) for r in rows}

    def delete(self, doc_ids: list[int], user_id: int) -> int:
        with connect(self._db) as conn, conn.transaction():
            # FOR UPDATE: 확인과 표시 사이에 다른 요청이 끼지 않게(deleted_at 열 권한으로 잠글 수 있다)
            rows = conn.execute(
                "SELECT id, author_user_id, is_auto FROM app.documents"
                " WHERE id = ANY(%s) AND deleted_at IS NULL FOR UPDATE",
                (doc_ids,),
            ).fetchall()
            forbidden = sorted(int(r[0]) for r in rows if r[2] or r[1] != user_id)
            if forbidden:
                raise DeleteForbidden(forbidden)
            done = conn.execute(
                "UPDATE app.documents SET deleted_at = now()"
                " WHERE id = ANY(%s) AND author_user_id = %s AND NOT is_auto AND deleted_at IS NULL RETURNING id",
                (doc_ids, user_id),
            ).fetchall()
        return len(done)
