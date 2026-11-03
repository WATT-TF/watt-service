from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from watt_be.api_common import (  # noqa: E402
    get_catalog,
    get_current_user,
    get_documents,
    get_report_service,
    get_report_store,
)
from watt_be.app import create_app  # noqa: E402
from watt_be.catalog import LoadNotAvailable  # noqa: E402
from watt_be.documents import StoredDocument  # noqa: E402
from watt_be.report_store import StoredEvent  # noqa: E402
from watt_be.reports import ExportFile, ReportCreated, ReportFailure  # noqa: E402
from watt_be.users import User  # noqa: E402

ME = User(7, "syn-me", "합성 사용자", "합성팀")
DEV = User(None, "dev", "개발", None)
ATTEMPT = uuid4()


class FakeService:
    def __init__(self, error=None):
        self.error, self.calls, self.exports = error, [], []

    def export(self, doc, fmt, user, *, preview=False):
        self.exports.append((doc.id, fmt, user) + (("preview",) if preview else ()))
        if self.error is not None:
            raise self.error
        media = {"pdf": "application/pdf", "hwpx": "application/hwp+zip"}.get(fmt, "text/html; charset=utf-8")
        return ExportFile(
            {"pdf": b"%PDF-", "hwpx": b"PK"}.get(fmt, "<p>합성</p>".encode()),
            media,
            f"운영보고서_주간_2025-04-14.{fmt}",
        )

    def create(self, req, user, data_basis, clock):
        self.calls.append((req, user, data_basis))
        if self.error is not None:
            raise self.error
        return ReportCreated(3, ATTEMPT)


def doc(number, format_="report"):
    return StoredDocument(number, "report", format_, "weekly" if format_ == "report" else None, "합성 보고서", 7,
                          "합성 사용자", "합성팀", False, datetime(2026, 1, 1, tzinfo=UTC))  # fmt: skip


class FakeDocs:
    def get(self, number):
        return {3: doc(3), 4: doc(4, "scrap")}.get(number)


class FakeEvents:
    def events(self, document_id):
        at = datetime(2026, 1, 1, tzinfo=UTC)
        return [
            StoredEvent(1, ATTEMPT, "started", "manual", "weekly", date(2025, 4, 14), None, None, None, None, None,
                        None, at),
            StoredEvent(2, ATTEMPT, "saved", "manual", "weekly", date(2025, 4, 14), "a" * 64, document_id, None, None,
                        None, None, at),
        ]  # fmt: skip


def client(service, user=ME):
    app = create_app()
    app.dependency_overrides[get_report_service] = lambda: service
    app.dependency_overrides[get_report_store] = lambda: FakeEvents()
    app.dependency_overrides[get_documents] = lambda: FakeDocs()
    app.dependency_overrides[get_catalog] = lambda: None
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


REQUEST = {"report_kind": "weekly", "period_start": "2025-04-14", "facility_ids": ["SYN-PV01"], "sections": ["daily"]}


def test_create_returns_document_and_attempt():
    service = FakeService()
    response = client(service).post("/api/documents/reports", json=REQUEST)
    assert response.status_code == 201
    assert response.json() == {"document_id": "doc_3", "attempt_id": str(ATTEMPT)}
    req, user, data_basis = service.calls[0]
    assert (req.kind, req.period_start, req.facility_ids, req.sections) == (
        "weekly", date(2025, 4, 14), ("SYN-PV01",), ("daily",))  # fmt: skip
    assert user is ME and data_basis["mode"] == "normal"


def test_defaults_mean_all_facilities_and_both_sections():
    service = FakeService()
    client(service).post("/api/documents/reports", json={"report_kind": "weekly", "period_start": "2025-04-14"})
    req = service.calls[0][0]
    assert (req.facility_ids, req.sections) == (None, ("daily", "facility"))


def test_check_failure_carries_stage():
    error = ReportFailure(422, "report_check_failed", "검증 실패", {"stage": "aggregate_check", "error_code": "x"})
    response = client(FakeService(error)).post("/api/documents/reports", json=REQUEST)
    assert response.status_code == 422
    assert response.json()["detail"] == {"error_code": "report_check_failed", "message": "검증 실패",
                                         "check": {"stage": "aggregate_check", "error_code": "x"}}  # fmt: skip


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (ReportFailure(501, "not_implemented", "월간"), 501, "not_implemented"),
        (ReportFailure(422, "period_incomplete", "끝나지 않음"), 422, "period_incomplete"),
        (LoadNotAvailable("서비스 적재 없음"), 503, "load_unavailable"),
    ],
)
def test_failures_map_to_status(error, status, code):
    response = client(FakeService(error)).post("/api/documents/reports", json=REQUEST)
    assert (response.status_code, response.json()["detail"]["error_code"]) == (status, code)


def test_dev_user_and_missing_db_are_refused():
    assert client(FakeService(), DEV).post("/api/documents/reports", json=REQUEST).status_code == 403
    assert client(None).post("/api/documents/reports", json=REQUEST).status_code == 503


def test_events_of_report_and_not_found_for_scrap():
    c = client(FakeService())
    body = c.get("/api/documents/doc_3/events").json()
    assert [e["event"] for e in body["items"]] == ["started", "saved"]
    assert body["items"][0] == {"attempt_id": str(ATTEMPT), "event": "started", "trigger": "manual",
                                "report_kind": "weekly", "period_start": "2025-04-14", "stage": None,
                                "error_code": None, "message": None, "detail": None,
                                "occurred_at": "2026-01-01T00:00:00+00:00"}  # fmt: skip
    assert c.get("/api/documents/doc_4/events").status_code == 404
    assert c.get("/api/documents/doc_9/events").status_code == 404
    assert c.get("/api/documents/bad/events").status_code == 404


def test_export_pdf_is_attachment_with_korean_filename():
    service = FakeService()
    response = client(service).get("/api/documents/doc_3/export", params={"format": "pdf"})
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("attachment;") and "filename*=UTF-8''%EC%9A%B4" in disposition
    assert service.exports == [(3, "pdf", ME)]


def test_export_hwpx_is_attachment():
    service = FakeService()
    response = client(service).get("/api/documents/doc_3/export", params={"format": "hwpx"})
    assert response.status_code == 200 and response.headers["content-type"] == "application/hwp+zip"
    disposition = response.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="report.hwpx"') and ".hwpx" in disposition.rsplit("''", 1)[1]
    assert service.exports == [(3, "hwpx", ME)]


def test_export_html_is_inline_and_default_is_pdf():
    c = client(FakeService())
    html = c.get("/api/documents/doc_3/export", params={"format": "html"})
    assert html.headers["content-type"].startswith("text/html") and html.headers["content-disposition"].startswith(
        "inline"
    )
    assert c.get("/api/documents/doc_3/export").headers["content-type"] == "application/pdf"


def test_export_preview_is_inline_html_only():
    service = FakeService()
    c = client(service)
    html = c.get("/api/documents/doc_3/export", params={"format": "html", "preview": "true"})
    assert html.status_code == 200 and html.headers["content-disposition"].startswith("inline")
    pdf = c.get("/api/documents/doc_3/export", params={"format": "pdf", "preview": "true"})
    assert (pdf.status_code, pdf.json()["detail"]["error_code"]) == (422, "bad_request")
    assert c.get("/api/documents/doc_3/export", params={"preview": "true"}).status_code == 422  # 기본 형식은 pdf
    assert c.get("/api/documents/doc_3/export", params={"format": "hwpx", "preview": "true"}).status_code == 422
    assert service.exports == [(3, "html", ME, "preview")]


def test_export_errors():
    c = client(FakeService())
    assert c.get("/api/documents/doc_3/export", params={"format": "docx"}).status_code == 422
    scrap = c.get("/api/documents/doc_4/export")  # 문서는 있지만 출력은 보고서만
    assert (scrap.status_code, scrap.json()["detail"]["error_code"]) == (501, "not_implemented")
    assert c.get("/api/documents/doc_9/export").status_code == 404
    failed = client(FakeService(ReportFailure(500, "export_failed", "출력 실패"))).get("/api/documents/doc_3/export")
    assert (failed.status_code, failed.json()["detail"]["error_code"]) == (500, "export_failed")
