import json
from datetime import UTC, datetime
from pathlib import Path

from watt_be.doc_builders import (
    alarm_scrap,
    can_delete,
    detail,
    list_item,
    parse_doc_id,
    question_scrap,
    ref_doc_numbers,
    report_document,
    signature,
)
from watt_be.documents import StoredDocument
from watt_be.history import StoredRecord
from watt_be.users import User
from watt_data.report import AlertSnapshot

ME = User(7, "syn-me", "합성 사용자", "합성팀")
BASIS = {"mode": "normal", "public_until": "2026-08-31"}


def record(**kw):
    base = dict(
        id=1, created_at=datetime(2026, 1, 1, tzinfo=UTC), query_id="q-1", question="  합성\n질의 ", status=None,
        error_code=None, model=None, ext_llm_model="m", elapsed_ms=1, user_login="u", user_name="가", user_team=None,
        auth_method="dev",
    )  # fmt: skip
    return StoredRecord(**(base | kw))


def stored(**kw):
    base = dict(id=5, category="question", format="scrap", report_kind=None, title="t", author_user_id=7,
                author_name="합성 사용자", author_team="합성팀", is_auto=False, created_at=datetime(2026, 1, 2, tzinfo=UTC))  # fmt: skip
    return StoredDocument(**(base | kw))


def test_doc_id_parsing():
    assert parse_doc_id("doc_51") == 51
    for bad in ("51", "doc_0", "doc_-1", "doc_x", "doc_51 ", "DOC_5"):
        assert parse_doc_id(bad) is None
    assert ref_doc_numbers([{"type": "scrap", "id": "doc_3"}, {"type": "alarm", "id": "doc_4"}, {"type": "report", "id": "x"}]) == [3]  # fmt: skip


def test_signature_ignores_key_order():
    assert signature({"a": 1, "b": "가"}) == signature({"b": "가", "a": 1})
    assert len(signature({})) == 8 and signature({"a": 1}) != signature({"a": 2})


def test_question_scrap_keeps_answer_and_trace():
    answer = {"status": "answered", "meta": {"model": "none", "prompt_version": "p0"}, "validation": {"ok": True}}
    doc = question_scrap(record(answer=answer, ref_docs=[{"type": "alarm", "id": "A"}]), ME, BASIS)
    assert doc.title == "합성 질의" and doc.body == answer and doc.author_user_id == 7 and doc.author_team == "합성팀"
    assert doc.source == {"type": "queries", "query_ids": ["q-1"]} and doc.ref_docs == [{"type": "alarm", "id": "A"}]
    assert doc.footer["signature"] == signature(answer) and doc.footer["model"] == "none"
    assert doc.data_basis["data_basis"] == BASIS and doc.data_basis["data_scope"]["source"] == "files"


def test_question_without_answer_is_skipped():
    assert question_scrap(record(error_code="other_error"), ME, BASIS) is None


def test_alarm_scrap_title_and_source():
    det = {"alert_id": "ZERO_GEN-XA-PV01-2025-01-01", "type_label": "발전량 0 기록", "facility": {"name": "합성 1호"},
           "period": {"start": "2025-01-01", "end": "2025-01-03"}}  # fmt: skip
    doc = alarm_scrap(det, "load-x", ME, BASIS)
    assert doc.title == "발전량 0 기록 · 합성 1호 · 2025-01-01~2025-01-03" and doc.category == "alarm"
    assert doc.source == {"type": "alarm", "alarm_id": det["alert_id"], "load_id": "load-x", "replay_generation": None}
    assert doc.data_basis["data_scope"]["load_id"] == "load-x"


def test_can_delete_rules():
    assert can_delete(stored(), ME)
    assert not can_delete(stored(author_user_id=8), ME)  # 남의 문서
    assert not can_delete(stored(is_auto=True, author_user_id=None), ME)  # 자동 보고서
    assert not can_delete(stored(), User(None, "dev", "dev", None))


def test_list_item_and_detail_references():
    item = list_item(stored(), ME)
    assert item["id"] == "doc_5" and item["author"] == {"name": "합성 사용자", "team": "합성팀"} and item["can_delete"]
    doc = stored(ref_docs=[{"type": "scrap", "id": "doc_3"}, {"type": "report", "id": "doc_4"}, {"type": "alarm", "id": "A"}],
                 data_basis={"data_basis": BASIS, "data_scope": {"source": "files"}})  # fmt: skip
    out = detail(doc, ME, {3: ("원본 제목", False), 4: ("지운 보고서", True)})
    assert [(r["title"], r["status"]) for r in out["references"]] == [
        ("원본 제목", "ok"),
        ("지운 보고서", "deleted"),
        (None, None),
    ]
    assert out["data_basis"] == BASIS and out["data_scope"] == {"source": "files"}


def test_list_item_scope_and_basis_match_detail():
    period = {"start": "2025-04-14", "end": "2025-04-20"}
    report = stored(category="report", format="report", report_kind="weekly",
                    data_basis={"data_basis": BASIS, "data_scope": {"source": "files"}},
                    source={"type": "report", "facility_ids": ["XA-PV01"], **period})  # fmt: skip
    item = list_item(report, ME)
    assert (
        item["answer_scope"]
        == {"facility_ids": ["XA-PV01"], "period": period}
        == detail(report, ME, {})["answer_scope"]
    )
    assert item["data_basis"] == BASIS
    assert list_item(stored(), ME)["data_basis"] is None  # 기록 없는 자료 기준은 null


def test_list_item_question_and_alarm_scope_match_detail():
    """질문 스크랩은 본문 figures·질의 조건, 알림 스크랩은 본문 period 로 목록에도 대상 기간을 채운다(상세와 같은 값)."""
    figures = [{"facility_id": "ALL", "period_start": "2025-07-01", "period_end": "2025-07-31"}]
    question = stored(source={"type": "queries", "query_ids": ["q-1"]}, body={"status": "answered", "figures": figures})
    scopes = [{"facility_ids": ["XA-PV01"], "period": None}]
    item = list_item(question, ME, scopes)
    assert (
        item["answer_scope"]
        == detail(question, ME, {}, scopes)["answer_scope"]
        == {
            "facility_ids": ["XA-PV01"],
            "period": {"start": "2025-07-01", "end": "2025-07-31"},
        }
    )
    alarm = stored(category="alarm", body={"alert_id": "A-1", "facility": {"id": "XB-PV02"},
                                           "period": {"start": "2025-08-03", "end": "2025-08-05"}})  # fmt: skip
    assert (
        list_item(alarm, ME)["answer_scope"]
        == detail(alarm, ME, {})["answer_scope"]
        == {
            "facility_ids": ["XB-PV02"],
            "period": {"start": "2025-08-03", "end": "2025-08-05"},
        }
    )
    empty = list_item(stored(), ME)["answer_scope"]  # 본문이 없으면(목록에서 안 읽은 종류) 모르는 칸은 null
    assert empty == {"facility_ids": None, "period": None}


def test_report_document_keeps_body_and_scope():
    fake = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달/contract/examples/weekly_fake.json"
    body = json.loads(fake.read_text(encoding="utf-8"))  # 계약 예시(가짜 값)
    new = report_document(body, AlertSnapshot("monitoring", "load-x", None, "r", ()), ME, BASIS, "att-1")
    assert (new.category, new.format, new.report_kind, new.author_user_id) == ("report", "report", "weekly", 7)
    assert new.body == body and new.footer["attempt_id"] == "att-1" and new.footer["signature"] == signature(body)
    assert new.data_basis["data_scope"] == {"source": "files", "cap_applied": True, "data_until": "2026-08-31",
                                            "load_id": "load-x", "replay_generation": None}  # fmt: skip
    stored = StoredDocument(5, new.category, new.format, new.report_kind, new.title, 7, ME.name, ME.team, False,
                            datetime(2026, 1, 1, tzinfo=UTC), new.data_basis, new.source, None, new.body, new.footer)  # fmt: skip
    scope = detail(stored, ME, {})["answer_scope"]
    assert scope == {"facility_ids": body["facilities"]["ids"],
                     "period": {"start": body["period"]["start"], "end": body["period"]["end"]}}  # fmt: skip
