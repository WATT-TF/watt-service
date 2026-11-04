from datetime import UTC, date, datetime

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from watt_be.api_common import get_current_user, get_documents, get_logs  # noqa: E402
from watt_be.app import create_app  # noqa: E402
from watt_be.logs import LogItem, LogPage, LogRecord, ResultCount  # noqa: E402
from watt_be.users import User  # noqa: E402

AT = datetime(2026, 1, 1, tzinfo=UTC)


class FakeLogs:
    def __init__(self):
        self.calls = []

    def counts(self, start, end):
        self.calls.append(("counts", start, end))
        return [ResultCount("pass", 1, 0, 2000.0, 2000)]

    def list(self, flt):
        self.calls.append(("list", flt))
        return LogPage(
            [LogItem("q-1", AT, "합성 질의", "가", None, "none", "pass", 2000, 0, "answered", "합성 요약")],
            1,
            3,
            ["none"],
        )

    def detail(self, query_id):
        if query_id != "q-1":
            return None
        return LogRecord("q-1", AT, "합성 질의", "u", "가", None, "dev", None, None, {"status": "answered"}, "none",
                         None, "m", None, None, 1, None, [{"type": "report", "id": "doc_4"}], None,
                         [{"id": "doc_5", "category": "question", "format": "scrap", "title": "t"}])  # fmt: skip


class FakeDocs:
    def titles(self, ids):
        return {4: ("보고서", False)} if 4 in ids else {}


def client(logs, docs=None):
    app = create_app()
    app.dependency_overrides[get_logs] = lambda: logs
    app.dependency_overrides[get_documents] = lambda: docs
    app.dependency_overrides[get_current_user] = lambda: User(1, "syn", "합성", None)
    return TestClient(app)


def test_summary_passes_period():
    logs = FakeLogs()
    body = client(logs).get("/api/logs/summary", params={"start": "2026-01-01", "end": "2026-01-31"}).json()
    assert body["total"] == 1 and body["pass_rate_pct"] == 100.0
    assert logs.calls == [("counts", date(2026, 1, 1), date(2026, 1, 31))]


def test_list_filters_and_shape():
    logs = FakeLogs()
    params = [("result", "pass"), ("result", "blocked"), ("model", "none"), ("q", " 합성 "), ("page", 2), ("size", 5)]
    body = client(logs).get("/api/logs", params=params).json()
    ((_, flt),) = logs.calls
    assert (flt.results, flt.model, flt.q, flt.page, flt.size) == (("pass", "blocked"), "none", "합성", 2, 5)
    assert body["facets"] == {"models": ["none"]} and body["total_all"] == 3 and body["items"][0]["latency_s"] == 2.0
    assert (body["items"][0]["status"], body["items"][0]["answer_summary"]) == ("answered", "합성 요약")


def test_list_rejects_unknown_result_and_reversed_period():
    c = client(FakeLogs())
    assert c.get("/api/logs", params={"result": "ok"}).json()["detail"]["error_code"] == "bad_request"
    reversed_ = c.get("/api/logs/summary", params={"start": "2026-02-01", "end": "2026-01-01"})
    assert reversed_.status_code == 422 and reversed_.json()["detail"]["error_code"] == "bad_request"


def test_detail_fills_reference_titles_and_documents():
    body = client(FakeLogs(), FakeDocs()).get("/api/logs/q-1").json()
    assert body["references"] == [{"type": "report", "id": "doc_4", "title": "보고서", "status": "ok"}]
    assert body["documents"][0]["id"] == "doc_5" and body["result"] == "pass" and body["attempts"] is None
    assert client(FakeLogs()).get("/api/logs/nope").status_code == 404


def test_without_db_is_503():
    response = client(None).get("/api/logs/summary")
    assert response.status_code == 503 and response.json()["detail"]["error_code"] == "history_disabled"
