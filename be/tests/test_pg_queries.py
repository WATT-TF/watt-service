"""실제 DB 왕복(질의 조회·데이터 카탈로그). make db-app-schema·user-add 와 서비스 적재 지정을 마친 DB 에
watt_app 비밀번호와 등록된 사용자를 줄 때만 돈다. 시험 행은 지우지 못하므로(추가만) query_id 를 합성 값으로 남긴다."""

import os
import uuid

import pytest

from watt_be.basis import PUBLIC_UNTIL
from watt_be.catalog import PgDataCatalog
from watt_be.history import PgHistoryStore, QaRecord
from watt_be.settings import DBSettings
from watt_be.users import PgUserStore

pytestmark = pytest.mark.skipif(
    not (os.environ.get("WATT_TEST_APP_DB_PASSWORD") and os.environ.get("WATT_TEST_USER_LOGIN")),
    reason="WATT_TEST_APP_DB_PASSWORD·WATT_TEST_USER_LOGIN 없음",
)


@pytest.fixture
def db():
    env = os.environ
    return DBSettings(
        host=env.get("WATT_TEST_DB_HOST", "localhost"),
        port=int(env.get("WATT_TEST_DB_PORT", "5432")),
        name=env.get("WATT_TEST_DB_NAME", "watt_local"),
        user="watt_app",
        password=env["WATT_TEST_APP_DB_PASSWORD"],
    )


def test_query_round_trip_keeps_conditions(db):
    user = PgUserStore(db).find_active(os.environ["WATT_TEST_USER_LOGIN"])
    assert user is not None
    store = PgHistoryStore(db)
    query_id = f"syn-{uuid.uuid4()}"
    answer = {"status": "answered", "answer_summary": "합성 요약", "meta": {"model": "none"}}
    scope = {"facility_ids": ["XA-PV01"], "period": None}
    refs = [{"type": "alarm", "id": "SYN-ALARM"}]
    store.save(QaRecord(query_id=query_id, question="합성 질의", user=user, auth_method="dev", answer_schema="v",
                        elapsed_ms=1, ext_llm_model="m", answer=answer, scope=scope, ref_docs=refs,
                        run_log={"syn": True}))  # fmt: skip
    row = store.find_query(query_id)
    assert row is not None and row.answer == answer and row.scope == scope and row.ref_docs == refs
    assert row.document_ids == ()
    recent = store.recent_queries(user.login_id, 5)
    assert recent[0].query_id == query_id and recent[0].answer_summary == "합성 요약"
    assert store.find_query(f"syn-missing-{uuid.uuid4()}") is None


def test_catalog_reads_service_load(db):
    catalog = PgDataCatalog(db)
    facilities = catalog.facilities(PUBLIC_UNTIL)
    assert facilities and all(f.data_end is None or f.data_end <= PUBLIC_UNTIL for f in facilities)
    assert all(f.name and f.region for f in facilities)
    latest = catalog.latest_dates(PUBLIC_UNTIL)
    assert latest.load_id and latest.generation is not None and latest.generation <= PUBLIC_UNTIL


def test_documents_round_trip_and_delete_rules(db):
    from watt_be.documents import DeleteForbidden, DocumentFilter, NewDocument, PgDocumentStore

    user = PgUserStore(db).find_active(os.environ["WATT_TEST_USER_LOGIN"])
    assert user is not None and user.id is not None
    docs = PgDocumentStore(db)
    query_id = f"syn-{uuid.uuid4()}"
    mine = NewDocument(category="question", format="scrap", title=f"합성 스크랩 {query_id}", author_user_id=user.id,
                       author_name=user.name, author_team=user.team, data_basis={}, source={"type": "queries",
                       "query_ids": [query_id]}, body={"syn": True})  # fmt: skip
    auto = NewDocument(category="alarm", format="report", report_kind="incident", title=f"합성 자동 {query_id}",
                       author_user_id=None, author_name="WATT AGENT", author_team=None, data_basis={},
                       source={"report_key": uuid.uuid4().hex * 2},  # 자동 보고서는 고유 키 필수(#93 제약·유일 인덱스)
                       body={}, is_auto=True)  # fmt: skip
    mine_id, auto_id = docs.add(mine), docs.add(auto)
    page = docs.list(DocumentFilter(user.id, user.team, q=query_id))
    assert {d.id for d in page.items} == {mine_id, auto_id}  # 자동 보고서는 늘 보인다
    stranger = user.id + 100000  # 다른 사용자·팀 없음
    assert {d.id for d in docs.list(DocumentFilter(stranger, None, q=query_id)).items} == {auto_id}
    assert {d.id for d in docs.list(DocumentFilter(stranger, None, "all", q=query_id)).items} == {mine_id, auto_id}
    history = PgHistoryStore(db)
    history.save(QaRecord(query_id=query_id, question="합성", user=user, auth_method="dev", answer_schema="v",
                          elapsed_ms=1, ext_llm_model="m", answer={"status": "answered"}))  # fmt: skip
    assert history.find_query(query_id).document_ids == (f"doc_{mine_id}",)  # 역조회
    with pytest.raises(DeleteForbidden):
        docs.delete([mine_id, auto_id], user.id)  # 자동 보고서가 섞이면 아무것도 안 지움
    assert docs.get(mine_id) is not None
    with pytest.raises(DeleteForbidden):
        docs.delete([mine_id], user.id + 100000)  # 남의 문서
    assert docs.delete([mine_id], user.id) == 1
    assert docs.delete([mine_id], user.id) == 0  # 이미 지운 문서
    assert docs.get(mine_id) is None and docs.titles([mine_id]) == {mine_id: (mine.title, True)}
    assert history.find_query(query_id).document_ids == ()


def test_logs_sql_result_matches_python_rule(db):
    from watt_be.logs import LogFilter, PgLogStore, result_of

    user = PgUserStore(db).find_active(os.environ["WATT_TEST_USER_LOGIN"])
    history, logs = PgHistoryStore(db), PgLogStore(db)
    tag = f"syn-log-{uuid.uuid4()}"
    cases = {
        "pass": dict(answer={"status": "answered", "meta": {"retry_count": 0}}),
        "retry_pass": dict(answer={"status": "partial", "meta": {"retry_count": 2}}),
        "refused": dict(answer={"status": "refused", "meta": {"retry_count": 1}}),
        "blocked": dict(error_code="schema_invalid", error_message="검증 실패"),
        "failed": dict(error_code="other_error", error_message="오류"),
    }
    for name, outcome in cases.items():
        history.save(QaRecord(query_id=f"{tag}-{name}", question=f"{tag} {name}", user=user, auth_method="dev",
                              answer_schema="v", elapsed_ms=1000, ext_llm_model="m", **outcome))  # fmt: skip
    page = logs.list(LogFilter(q=tag, size=10))
    assert page.total == 5 and page.total_all >= 5
    for item in page.items:
        expected = item.query_id.rsplit("-", 1)[1] if "retry" not in item.query_id else "retry_pass"
        rec = logs.detail(item.query_id)
        assert item.result == expected == result_of(rec.error_code, rec.answer)
    only = logs.list(LogFilter(results=("blocked", "failed"), q=tag))
    assert {i.result for i in only.items} == {"blocked", "failed"}
    assert sum(c.count for c in logs.counts(None, None)) >= 5
