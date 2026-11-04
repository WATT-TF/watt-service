from dataclasses import replace
from datetime import UTC, datetime

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from watt_be.api_common import get_catalog, get_current_user, get_documents, get_store  # noqa: E402
from watt_be.app import create_app  # noqa: E402
from watt_be.catalog import AlertNotFound  # noqa: E402
from watt_be.documents import DeleteForbidden, DocumentPage, StoredDocument  # noqa: E402
from watt_be.history import StoredRecord  # noqa: E402
from watt_be.users import User  # noqa: E402

ME = User(7, "syn-me", "합성 사용자", "합성팀")
OTHER = User(8, "syn-other", "다른 사용자", "합성팀")
ANSWER = {"status": "answered", "meta": {"model": "none"}}


class FakeDocs:
    """PgDocumentStore 와 같은 삭제 규칙(본인 문서만·자동 보고서 제외·이미 지운 것은 세지 않음)."""

    def __init__(self):
        self.rows: dict[int, StoredDocument] = {}
        self.deleted: set[int] = set()
        self.last_filter = None

    def add(self, doc):
        n = len(self.rows) + 1
        self.rows[n] = StoredDocument(
            n, doc.category, doc.format, doc.report_kind, doc.title, doc.author_user_id, doc.author_name,
            doc.author_team, doc.is_auto, datetime(2026, 1, 1, tzinfo=UTC), doc.data_basis, doc.source,
            doc.ref_docs, doc.body, doc.footer,
        )  # fmt: skip
        return n

    def list(self, flt):
        self.last_filter = flt
        live = [d for n, d in self.rows.items() if n not in self.deleted]
        return DocumentPage(live, len(live), len(live))

    def get(self, n):
        return self.rows.get(n) if n not in self.deleted else None

    def titles(self, ids):
        return {n: (self.rows[n].title, n in self.deleted) for n in ids if n in self.rows}

    def delete(self, ids, user_id):
        live = [self.rows[n] for n in ids if n in self.rows and n not in self.deleted]
        bad = [d.id for d in live if d.is_auto or d.author_user_id != user_id]
        if bad:
            raise DeleteForbidden(bad)
        self.deleted |= {d.id for d in live}
        return len(live)


class FakeHistory:
    def __init__(self, rows):
        self.rows = rows

    def find_query(self, query_id):
        return self.rows.get(query_id)


class FakeCatalog:
    def latest_dates(self, until):
        raise OSError("db down")  # 자료 기준 날짜만 비고 저장은 된다

    def alert_detail(self, alert_id):
        if alert_id != "A-1":
            raise AlertNotFound(alert_id)
        return "load-x", {"alert_id": "A-1", "type_label": "합성 유형", "facility": {"name": "합성 1호"}, "period": {}}


def qrow(query_id, **kw):
    base = dict(id=1, created_at=datetime(2026, 1, 1, tzinfo=UTC), query_id=query_id, question=f"질문 {query_id}",
                status=None, error_code=None, model=None, ext_llm_model="m", elapsed_ms=1, user_login="u",
                user_name="가", user_team=None, auth_method="dev")  # fmt: skip
    return StoredRecord(**(base | kw))


def client(docs, user=ME, history=None):
    app = create_app()
    app.dependency_overrides[get_documents] = lambda: docs
    app.dependency_overrides[get_store] = lambda: history
    app.dependency_overrides[get_catalog] = lambda: FakeCatalog()
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def history():
    return FakeHistory({"ok": qrow("ok", answer=ANSWER), "fail": qrow("fail", error_code="other_error")})


def test_question_scraps_skip_cards_without_answer():
    docs = FakeDocs()
    response = client(docs, history=history()).post("/api/documents/scraps", json={"source": {"type": "queries", "query_ids": ["ok", "fail"]}})  # fmt: skip
    assert response.status_code == 201 and response.json() == {"document_ids": ["doc_1"], "skipped": 1}
    assert docs.rows[1].body == ANSWER and docs.rows[1].author_user_id == ME.id


def test_unknown_query_creates_nothing():
    docs = FakeDocs()
    response = client(docs, history=history()).post("/api/documents/scraps", json={"source": {"type": "queries", "query_ids": ["ok", "nope"]}})  # fmt: skip
    assert response.status_code == 404 and docs.rows == {}


def test_alarm_scrap_and_not_found():
    docs = FakeDocs()
    c = client(docs)
    assert c.post("/api/documents/scraps", json={"source": {"type": "alarm", "alarm_id": "A-1"}}).status_code == 201
    assert docs.rows[1].source["load_id"] == "load-x" and docs.rows[1].category == "alarm"
    assert c.post("/api/documents/scraps", json={"source": {"type": "alarm", "alarm_id": "B"}}).status_code == 404


def test_smp_scrap_not_implemented_and_dev_user_forbidden():
    assert client(FakeDocs()).post("/api/documents/scraps", json={"source": {"type": "smp"}}).status_code == 501
    dev = client(FakeDocs(), User(None, "dev", "dev", None), history())
    response = dev.post("/api/documents/scraps", json={"source": {"type": "queries", "query_ids": ["ok"]}})
    assert response.status_code == 403


def test_list_passes_filters_and_marks_can_delete():
    docs = FakeDocs()
    client(docs, history=history()).post("/api/documents/scraps", json={"source": {"type": "queries", "query_ids": ["ok"]}})  # fmt: skip
    body = client(docs, OTHER).get("/api/documents", params=[("scope", "team"), ("category", "question"),
                                                              ("format", "scrap"), ("q", " 질문 "), ("page", 2)]).json()  # fmt: skip
    flt = docs.last_filter
    assert (flt.scope, flt.categories, flt.formats, flt.q, flt.page, flt.team) == ("team", ("question",), ("scrap",), "질문", 2, "합성팀")  # fmt: skip
    assert body["items"][0]["can_delete"] is False and body["total_all"] == 1  # OTHER 에게는 남의 문서
    item = body["items"][0]  # 목록에도 자료 기준. figures 없는 답이라 설비·기간은 모름(null)
    assert item["data_basis"]["mode"] == "normal" and item["answer_scope"] == {"facility_ids": None, "period": None}


def test_list_report_filters():
    docs = FakeDocs()
    params = [("category", "report"), ("report_kind", "weekly"), ("report_kind", "monthly")]
    assert client(docs).get("/api/documents", params=params).status_code == 200
    assert (docs.last_filter.categories, docs.last_filter.report_kinds) == (("report",), ("weekly", "monthly"))
    assert client(docs).get("/api/documents", params=[("report_kind", "daily")]).status_code == 422


def test_list_scope_all_is_accepted_and_unknown_scope_is_422():
    docs = FakeDocs()
    assert client(docs).get("/api/documents", params={"scope": "all"}).status_code == 200
    assert docs.last_filter.scope == "all"
    assert client(docs).get("/api/documents", params={"scope": "everyone"}).status_code == 422


def test_detail_and_bad_id():
    docs = FakeDocs()
    c = client(docs, history=history())
    c.post("/api/documents/scraps", json={"source": {"type": "queries", "query_ids": ["ok"]}})
    out = c.get("/api/documents/doc_1").json()
    assert out["body"] == ANSWER and out["footer"]["query_ids"] == ["ok"] and out["data_basis"]["mode"] == "normal"
    assert set(out["answer_scope"]) == {"facility_ids", "period"}
    assert c.get("/api/documents/1").status_code == 404 and c.get("/api/documents/doc_9").status_code == 404


def test_detail_answer_scope_reads_saved_scope():
    """설비 2기 이상(figures 에 ALL): 조건으로 물었으면 그 설비, 질문 글에만 썼으면 모름(null)."""
    several = {"status": "answered", "figures": [{"facility_id": "ALL", "period_start": "2025-07-01",
                                                  "period_end": "2025-07-31"}]}  # fmt: skip
    scope = {"facility_ids": ["XA-PV01", "XC-PV03"], "period": {"start": "2025-07-01", "end": "2025-07-31"}}
    rows = FakeHistory({"scoped": qrow("scoped", answer=several, scope=scope), "free": qrow("free", answer=several)})
    docs = FakeDocs()
    c = client(docs, history=rows)
    c.post("/api/documents/scraps", json={"source": {"type": "queries", "query_ids": ["scoped", "free"]}})
    assert c.get("/api/documents/doc_1").json()["answer_scope"]["facility_ids"] == ["XA-PV01", "XC-PV03"]
    assert c.get("/api/documents/doc_2").json()["answer_scope"] == {
        "facility_ids": None,
        "period": {"start": "2025-07-01", "end": "2025-07-31"},
    }
    listed = {i["id"]: i["answer_scope"] for i in c.get("/api/documents").json()["items"]}  # 목록도 상세와 같은 값
    assert listed == {d: c.get(f"/api/documents/{d}").json()["answer_scope"] for d in ("doc_1", "doc_2")}


def test_delete_rules_other_auto_and_already_deleted():
    docs = FakeDocs()
    client(docs, history=history()).post("/api/documents/scraps", json={"source": {"type": "queries", "query_ids": ["ok"]}})  # fmt: skip
    docs.rows[2] = replace(docs.rows[1], id=2, is_auto=True, author_user_id=None, author_name="WATT AGENT")
    assert client(docs, OTHER).delete("/api/documents/doc_1").status_code == 403  # 남의 문서
    assert client(docs).delete("/api/documents/doc_2").status_code == 403  # 자동 보고서
    assert client(docs).delete("/api/documents/doc_1").status_code == 204
    assert client(docs).delete("/api/documents/doc_1").status_code == 404  # 이미 지운 문서
    assert client(docs).get("/api/documents/doc_1").status_code == 404


def test_bulk_delete_is_all_or_nothing():
    docs = FakeDocs()
    c = client(docs, history=history())
    for _ in range(2):
        c.post("/api/documents/scraps", json={"source": {"type": "queries", "query_ids": ["ok"]}})
    docs.rows[3] = replace(docs.rows[1], id=3, author_user_id=OTHER.id)
    assert c.post("/api/documents/bulk-delete", json={"ids": ["doc_1", "doc_3"]}).status_code == 403
    assert docs.deleted == set()
    assert c.post("/api/documents/bulk-delete", json={"ids": ["doc_1", "doc_2", "doc_9"]}).json() == {"deleted": 2}
    assert c.post("/api/documents/bulk-delete", json={"ids": ["x"]}).status_code == 422
