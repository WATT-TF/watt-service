from datetime import UTC, date, datetime

import pytest

from watt_be.basis import DATA_START, PUBLIC_UNTIL
from watt_be.history import StoredRecord
from watt_be.queries import QueryInputError, QueryRequest, agent_question, recent_item, refs_json, result, validate

LAST = PUBLIC_UNTIL.isoformat()  # 공개 상한 날까지는 받는다


def req(**kw):
    return QueryRequest.model_validate({"question": "합성 질의", **kw})


def row(**kw):
    base = dict(
        id=3, created_at=datetime(2026, 1, 1, tzinfo=UTC), query_id="q-1", question="합성 질의", status=None,
        error_code=None, model=None, ext_llm_model="m", elapsed_ms=12, user_login="u", user_name="가", user_team=None,
        auth_method="dev",
    )  # fmt: skip
    return StoredRecord(**(base | kw))


def code_of(body):
    with pytest.raises(QueryInputError) as info:
        validate(body)
    return info.value.code


def test_valid_inputs_pass():
    validate(req())
    validate(req(scope={"facility_ids": ["XA-PV01"], "period": {"start": "2025-01-01", "end": LAST}}))
    validate(req(references=[{"type": "alarm", "id": "A-1"}, {"type": "smp", "smp_kind": "max", "start": "2025-01-01", "end": "2025-01-31"}]))  # fmt: skip


def test_too_many_references():
    assert code_of(req(references=[{"type": "alarm", "id": f"A-{n}"} for n in range(4)])) == "too_many_references"


def test_scope_and_references_together_rejected():
    assert code_of(req(scope={"facility_ids": []}, references=[{"type": "alarm", "id": "A"}])) == "bad_request"


def test_period_before_data_start_is_out_of_range():
    earlier = date(DATA_START.year - 1, 1, 1).isoformat()
    assert code_of(req(scope={"period": {"start": earlier, "end": "2025-01-31"}})) == "out_of_range"
    assert code_of(req(references=[{"type": "efos", "start": earlier, "end": "2025-01-31"}])) == "out_of_range"
    first = DATA_START.isoformat()
    validate(req(scope={"period": {"start": first, "end": first}}))  # 첫날은 받는다


def test_period_after_public_until_is_out_of_range():
    later = date(PUBLIC_UNTIL.year + 1, 1, 1).isoformat()
    assert code_of(req(scope={"period": {"start": "2025-01-01", "end": later}})) == "out_of_range"
    assert code_of(req(references=[{"type": "efos", "start": "2025-01-01", "end": later}])) == "out_of_range"


def test_reversed_period_and_missing_fields():
    assert code_of(req(scope={"period": {"start": "2025-02-01", "end": "2025-01-01"}})) == "bad_request"
    assert code_of(req(references=[{"type": "report"}])) == "bad_request"
    assert code_of(req(references=[{"type": "smp", "start": "2025-01-01", "end": "2025-01-02"}])) == "bad_request"
    assert code_of(req(references=[{"type": "efos"}])) == "bad_request"


def test_agent_question_puts_conditions_first_and_keeps_question_last():
    text = agent_question(req(scope={"facility_ids": ["XA-PV01", "XB-PV02"], "period": {"start": "2025-01-01", "end": "2025-01-31"}}))  # fmt: skip
    assert text.splitlines() == ["[조건] 설비 XA-PV01, XB-PV02 · 기간 2025-01-01~2025-01-31", "합성 질의"]
    refs = agent_question(req(references=[{"type": "alarm", "id": "A-1"}, {"type": "scrap", "id": "doc_2"}]))
    assert refs.splitlines() == ["[참고] 알림 A-1", "[참고] 스크랩 doc_2", "합성 질의"]
    assert agent_question(req()) == "합성 질의"


def test_refs_json_drops_empty_fields():
    assert refs_json(req(references=[{"type": "alarm", "id": "A-1"}])) == [{"type": "alarm", "id": "A-1"}]
    assert refs_json(req()) is None


def test_result_states():
    done = result(row(answer={"status": "answered"}, status="answered", ref_docs=[{"type": "alarm", "id": "A"}]))
    assert done["state"] == "done" and done["answer"] == {"status": "answered"} and done["error"] is None
    assert done["references"] == [{"type": "alarm", "id": "A", "title": None, "status": None}]
    assert done["data_scope"]["source"] == "files" and done["data_scope"]["cap_applied"] is False
    blocked = result(row(error_code="schema_invalid", error_message="검증 실패"))
    assert blocked["state"] == "blocked" and blocked["blocked"]["reason"] == "검증 실패" and blocked["answer"] is None
    failed = result(row(error_code="other_error", error_message="오류"))
    assert failed["state"] == "failed" and failed["error"] == {"error_code": "other_error", "message": "오류"}


def test_recent_item():
    item = recent_item(row(status="partial", answer_summary="요약"))
    assert item["answer_summary"] == "요약" and item["state"] == "done" and item["created_at"].startswith("2026-01-01")
