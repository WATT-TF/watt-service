import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from watt_be.basis import NORMAL, Clock
from watt_be.reports import ReportFailure, ReportRequest, ReportService
from watt_be.users import User
from watt_data.paths import find_data_dir
from watt_data.report import AlertSnapshot, ReportCheckFailed, ReportRequestError

ME = User(7, "syn-me", "합성 사용자", "합성팀")
# 계약 예시(가짜 값). 실제 값은 테스트에 고정하지 않는다
FAKE = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달/contract/examples/weekly_fake.json"
BASIS = {"mode": "normal", "as_of_date": "2026-09-01"}


def fake_body():
    body = json.loads(FAKE.read_text(encoding="utf-8"))
    for check in body["verification"]:
        if check["check"] == "duplicate_key":  # data 함수는 not_run 으로 두고 be 가 채운다
            check.update(result="not_run", detail={"reason": "be 저장 단계에서 판정"})
    return body


class FakeStore:
    def __init__(self, fail_start=False, fail_save=False):
        self.events, self.docs = [], []
        self.fail_start, self.fail_save = fail_start, fail_save

    def add_event(self, event):
        if self.fail_start and event.event == "started":
            raise OSError("db down")
        self.events.append(event)

    def save(self, doc, event):
        if self.fail_save:
            raise OSError("db down")
        self.docs.append(doc)
        self.events.append(event)
        return len(self.docs)

    def save_auto(self, doc, event):  # PgReportStore 와 같이 고유 키가 겹치면 skipped_duplicate
        same = next((n for n, d in enumerate(self.docs, 1) if d.source["report_key"] == doc.source["report_key"]), None)
        if same is not None:
            self.events.append(replace(event, event="skipped_duplicate", document_id=same))
            return same, False
        return self.save(doc, event), True

    def kinds(self):
        return [(e.event, e.stage) for e in self.events]


REPLAY = Clock("replay", date(2025, 6, 1), date(2025, 5, 31), 3)


class FakeAlerts:
    def snapshot(self, clock):
        if clock.replay:
            return AlertSnapshot("replay", None, clock.replay_generation, "rule-r", ())
        return AlertSnapshot("monitoring", "load-x", None, "rule-x", ())


class Builder:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        if self.error is not None:
            raise self.error
        return self.result if self.result is not None else fake_body()


def service(store=None, build=None):
    return ReportService(store or FakeStore(), FakeAlerts(), build or Builder())


def weekly(**kw):
    return ReportRequest(kw.pop("kind", "weekly"), date(2025, 4, 14), kw.pop("ids", None), **kw)


def test_create_saves_document_with_events_and_manual_duplicate_check():
    store, build = FakeStore(), Builder()
    created = service(store, build).create(weekly(), ME, BASIS, NORMAL)
    assert created.document_id == 1
    assert store.kinds() == [("started", None), ("validated", None), ("saved", None)]
    assert len({e.attempt_id for e in store.events}) == 1 and store.events[0].attempt_id == created.attempt_id
    ((args, kwargs),) = build.calls
    assert args == ("weekly", date(2025, 4, 14), None, ["daily", "facility"])
    assert kwargs["mode"] == "normal" and kwargs["alerts"].load_id == "load-x"
    doc = store.docs[0]
    assert (doc.category, doc.format, doc.report_kind, doc.is_auto) == ("report", "report", "weekly", False)
    assert doc.source["report_key"] == doc.body["basis"]["report_key"] == store.events[-1].report_key
    assert doc.source["facility_ids"] == doc.body["facilities"]["ids"]
    assert doc.data_basis["data_scope"]["load_id"] == "load-x"
    duplicate = next(c for c in doc.body["verification"] if c["check"] == "duplicate_key")
    assert duplicate["result"] == "not_applicable"


def test_replay_clock_builds_with_virtual_as_of_and_replay_alerts():
    store, build = FakeStore(), Builder()
    service(store, build).create(weekly(), ME, BASIS, REPLAY)
    kwargs = build.calls[0][1]
    assert (kwargs["mode"], kwargs["as_of"]) == ("replay", date(2025, 6, 1))
    assert (kwargs["alerts"].source, kwargs["alerts"].replay_generation) == ("replay", 3)


def test_bad_section_is_rejected_before_any_event():
    store = FakeStore()
    with pytest.raises(ReportFailure) as section:
        service(store).create(weekly(sections=("daily", "summary")), ME, BASIS, NORMAL)
    assert (section.value.status, section.value.code) == (422, "section_invalid")
    assert store.events == []


def test_monthly_goes_to_body_function_like_weekly():
    """월간도 같은 순서(시작 → 본문 → 검증 → 저장)로 만든다. 일별 절을 받을지는 data 가 정한다(월간은 버림)."""
    store, build = FakeStore(), Builder()
    service(store, build).create(weekly(kind="monthly"), ME, BASIS, NORMAL)
    assert build.calls[0][0][0] == "monthly"
    assert store.kinds() == [("started", None), ("validated", None), ("saved", None)]


def test_request_error_from_data_closes_attempt_with_failed():
    store = FakeStore()
    build = Builder(error=ReportRequestError("facility_invalid", "기록 없는 설비"))
    with pytest.raises(ReportFailure) as err:
        service(store, build).create(weekly(ids=("SYN-PV01",)), ME, BASIS, NORMAL)
    assert (err.value.status, err.value.code) == (422, "facility_invalid")
    assert store.kinds() == [("started", None), ("failed", "request")]
    assert build.calls[0][0][2] == ["SYN-PV01"]


def test_check_failure_returns_stage_and_records_it():
    store = FakeStore()
    build = Builder(error=ReportCheckFailed("row_check_04", "row_mismatch", {"mismatched": 1}))
    with pytest.raises(ReportFailure) as err:
        service(store, build).create(weekly(), ME, BASIS, NORMAL)
    assert (err.value.status, err.value.code) == (422, "report_check_failed")
    assert err.value.check == {"stage": "row_check_04", "error_code": "row_mismatch"}
    failed = store.events[-1]
    assert (failed.event, failed.stage, failed.error_code, failed.detail) == (
        "failed", "row_check_04", "row_mismatch", {"mismatched": 1})  # fmt: skip


def test_body_outside_contract_is_not_saved():
    store, body = FakeStore(), fake_body()
    body["extra"] = 1
    with pytest.raises(ReportFailure) as err:
        service(store, Builder(result=body)).create(weekly(), ME, BASIS, NORMAL)
    assert (err.value.status, err.value.code) == (500, "report_schema_invalid")
    assert store.kinds() == [("started", None), ("failed", "schema_check")] and store.docs == []


def test_unexpected_build_error_is_recorded():
    store = FakeStore()
    with pytest.raises(ReportFailure) as err:
        service(store, Builder(error=ValueError("bad"))).create(weekly(), ME, BASIS, NORMAL)
    assert (err.value.status, store.kinds()[-1]) == (500, ("failed", "build"))


def test_save_failure_records_failed_save():
    store = FakeStore(fail_save=True)
    with pytest.raises(ReportFailure) as err:
        service(store).create(weekly(), ME, BASIS, NORMAL)
    assert (err.value.status, err.value.code) == (503, "storage_unavailable")
    assert store.kinds() == [("started", None), ("validated", None), ("failed", "save")]


def test_start_event_failure_stops_before_building():
    store, build = FakeStore(fail_start=True), Builder()
    with pytest.raises(ReportFailure) as err:
        service(store, build).create(weekly(), ME, BASIS, NORMAL)
    assert err.value.status == 503 and build.calls == []


@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_real_body_function_passes_contract():
    """data build_report_body 를 그대로 불러 저장까지(가짜 저장소). 값은 보지 않고 계약 통과·기록 순서만 본다."""
    store = FakeStore()
    service_ = ReportService(store, FakeAlerts())
    service_.create(ReportRequest("weekly", date(2025, 4, 14), None), ME, BASIS, NORMAL)
    assert store.kinds() == [("started", None), ("validated", None), ("saved", None)]
    assert store.docs[0].body["period"]["start"] == "2025-04-14"


@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_real_monthly_body_passes_contract():
    """월간 본문(P3-D04)도 그대로 계약 재검증·저장까지 간다. 일별 절을 요청해도 data 가 월간에서 뺀다."""
    store = FakeStore()
    ReportService(store, FakeAlerts()).create(ReportRequest("monthly", date(2025, 4, 1), None), ME, BASIS, NORMAL)
    assert store.kinds() == [("started", None), ("validated", None), ("saved", None)]
    body = store.docs[0].body
    assert (body["kind"], body["period"]["start"], body["period"]["end"]) == ("monthly", "2025-04-01", "2025-04-30")
    assert store.docs[0].report_kind == "monthly"


def stored(body, number=5):
    from datetime import UTC, datetime

    from watt_be.documents import StoredDocument

    return StoredDocument(number, "report", "report", "weekly", body["title"], 7, ME.name, ME.team, False,
                          datetime(2026, 1, 1, tzinfo=UTC), {}, {"report_key": "c" * 64}, None, body, {})  # fmt: skip


def exporter(store, html=None, pdf=None, hwpx=None, authors=None):
    def render_html(body, author=None):
        if isinstance(html, Exception):
            raise html
        if authors is not None:
            authors.append(author)
        return "<p>합성</p>"

    def render_pdf(text):
        if isinstance(pdf, Exception):
            raise pdf
        return b"%PDF-1.7 synthetic"

    def render_hwpx(body, author):
        if isinstance(hwpx, Exception):
            raise hwpx
        if authors is not None:
            authors.append(author)
        return b"PK synthetic"

    return ReportService(store, FakeAlerts(), Builder(), render_html, render_pdf, render_hwpx)


def test_export_records_exported_with_format():
    store = FakeStore()
    file = exporter(store).export(stored(fake_body()), "pdf", ME)
    assert (file.media_type, file.filename) == ("application/pdf", "운영보고서_주간_2025-04-14.pdf")
    (event,) = store.events
    assert (event.event, event.trigger, event.document_id, event.report_key) == ("exported", "export", 5, "c" * 64)
    assert event.detail["format"] == "pdf" and event.period_start == date(2025, 4, 14)
    html = exporter(FakeStore()).export(stored(fake_body()), "html", ME)
    assert html.media_type.startswith("text/html") and html.content == "<p>합성</p>".encode()


def test_export_hwpx_records_format_and_passes_document_author():
    from watt_be.report_hwpx_fields import Author

    store, authors = FakeStore(), []
    file = exporter(store, authors=authors).export(stored(fake_body()), "hwpx", ME)
    assert (file.media_type, file.filename, file.content) == (
        "application/hwp+zip",
        "운영보고서_주간_2025-04-14.hwpx",
        b"PK synthetic",
    )
    assert authors == [Author(ME.name, ME.team)]
    (event,) = store.events
    assert event.detail == {"format": "hwpx", "template_version": "report-hwpx-0.2", "bytes": len(b"PK synthetic")}


@pytest.mark.parametrize("fmt", ["html", "pdf"])
def test_export_html_and_pdf_pass_document_author(fmt):
    """PDF·HTML 머리의 작성자 줄도 한글 보고서와 같은 문서 작성자다(출력한 사람이 아니다)."""
    from watt_be.report_hwpx_fields import Author

    authors = []
    exporter(FakeStore(), authors=authors).export(stored(fake_body()), fmt, ME)
    assert authors == [Author(ME.name, ME.team)]


def test_export_hwpx_failure_and_unsupported_kind():
    from watt_be.report_export import UnsupportedReport

    store = FakeStore()
    with pytest.raises(ReportFailure) as err:
        exporter(store, hwpx=ValueError("양식 칸 값 없음")).export(stored(fake_body()), "hwpx", ME)
    assert [(e.event, e.stage, e.detail) for e in store.events] == [("failed", "export_hwpx", {"format": "hwpx"})]
    weekly = FakeStore()
    with pytest.raises(ReportFailure) as err:
        exporter(weekly, hwpx=UnsupportedReport("weekly")).export(stored(fake_body()), "hwpx", ME)
    assert (err.value.status, err.value.code, weekly.events) == (501, "not_implemented", [])
    assert "HWPX" in err.value.message


def test_export_failure_keeps_document_and_records_stage():
    store = FakeStore()
    with pytest.raises(ReportFailure) as err:
        exporter(store, pdf=OSError("pango")).export(stored(fake_body()), "pdf", ME)
    assert (err.value.status, err.value.code) == (500, "export_failed")
    assert [(e.event, e.stage, e.error_code) for e in store.events] == [("failed", "export_pdf", "export_failed")]


def test_preview_records_no_exported_and_marks_failure():
    store = FakeStore()
    html = exporter(store).export(stored(fake_body()), "html", ME, preview=True)
    assert html.content == "<p>합성</p>".encode() and store.events == []
    with pytest.raises(ReportFailure) as err:
        exporter(store, html=ValueError("빠진 칸")).export(stored(fake_body()), "html", ME, preview=True)
    assert (err.value.status, err.value.code) == (500, "export_failed")
    assert [(e.event, e.stage, e.detail) for e in store.events] == [
        ("failed", "export_html", {"format": "html", "preview": True})
    ]


def test_export_of_unsupported_kind_is_501_without_event():
    from watt_be.report_export import UnsupportedReport

    store = FakeStore()
    with pytest.raises(ReportFailure) as err:
        exporter(store, html=UnsupportedReport("monthly")).export(stored(fake_body()), "html", ME)
    assert err.value.status == 501 and store.events == []


def test_auto_report_without_user_is_watt_agent_and_skips_same_key():
    store = FakeStore()
    first = service(store).create(weekly(), None, BASIS, NORMAL)
    again = service(store).create(weekly(), None, BASIS, NORMAL)
    assert (first.created, again.created, again.document_id) == (True, False, first.document_id)
    doc = store.docs[0]
    assert (doc.is_auto, doc.author_user_id, doc.author_name, doc.author_team) == (True, None, "WATT AGENT", None)
    duplicate = next(c for c in doc.body["verification"] if c["check"] == "duplicate_key")
    assert duplicate["result"] == "pass"
    assert {e.trigger for e in store.events} == {"backfill"} and {e.user_id for e in store.events} == {None}
    assert [e.event for e in store.events][-1] == "skipped_duplicate" and len(store.docs) == 1
