from dataclasses import replace
from datetime import UTC, datetime

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from watt_be.api_common import get_store  # noqa: E402
from watt_be.app import create_app, get_agent, get_current_user  # noqa: E402
from watt_be.history import QaRecord, StoredRecord  # noqa: E402
from watt_be.ports import AgentFailure  # noqa: E402
from watt_be.users import User  # noqa: E402

ME = User(7, "syn-me", "합성 사용자", "합성팀")
OTHER = User(8, "syn-other", "다른 사용자", "합성팀")
ANSWER = {"status": "answered", "answer_summary": "합성 요약", "meta": {"model": "none"}}


class FakeAgent:
    def __init__(self, result=None, failure=None):
        self.result, self.failure, self.questions = result, failure, []

    def ask(self, query_id, question):
        self.questions.append(question)
        if self.failure:
            raise self.failure
        return self.result


class FakeStore:
    def __init__(self):
        self.records: list[QaRecord] = []

    def save(self, record):
        self.records.append(record)
        return len(self.records)

    def _row(self, i):
        r = self.records[i - 1]
        return StoredRecord(
            i, datetime(2026, 1, 1, tzinfo=UTC), r.query_id, r.question, r.status, r.error_code, None,
            r.ext_llm_model, r.elapsed_ms, r.user.login_id, r.user.name, r.user.team, r.auth_method, r.answer,
            r.error_message, r.scope, r.ref_docs,
        )  # fmt: skip

    def find_query(self, query_id):
        found = [i for i, r in enumerate(self.records, 1) if r.query_id == query_id]
        return self._row(found[-1]) if found else None

    def recent_queries(self, user_login, limit):
        rows = [self._row(i) for i in range(len(self.records), 0, -1)]
        rows = [r for r in rows if user_login is None or r.user_login == user_login]
        return [replace(r, answer_summary=(r.answer or {}).get("answer_summary")) for r in rows[:limit]]


def client(agent, store, user=ME):
    app = create_app()
    app.dependency_overrides[get_agent] = lambda: agent
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def test_ask_done_saves_conditions_and_returns_saved_row():
    store, agent = FakeStore(), FakeAgent(result=ANSWER)
    body = {"question": "합성 질의", "scope": {"facility_ids": ["XA-PV01"], "period": {"start": "2025-01-01", "end": "2025-01-31"}}}  # fmt: skip
    response = client(agent, store).post("/api/queries", json=body)
    assert response.status_code == 200
    out = response.json()
    assert out["state"] == "done" and out["answer"] == ANSWER and out["history_id"] == 1 and len(out["query_id"]) == 36
    assert out["scope"]["facility_ids"] == ["XA-PV01"] and out["document_ids"] == []
    (record,) = store.records
    assert record.question == "합성 질의" and record.scope["period"] == {"start": "2025-01-01", "end": "2025-01-31"}
    assert agent.questions[0].startswith("[조건] 설비 XA-PV01")  # ai 에는 조건을 붙인 문장
    # 합성 답에는 figures 가 없다 → 설비·기간은 질문할 때 고른 조건
    assert out["answer_scope"] == {"facility_ids": ["XA-PV01"], "period": {"start": "2025-01-01", "end": "2025-01-31"}}


@pytest.mark.parametrize(("code", "state"), [("schema_invalid", "blocked"), ("other_error", "failed")])
def test_agent_failure_is_200_with_state_and_saved(code, state):
    store = FakeStore()
    response = client(FakeAgent(failure=AgentFailure(code, "합성 오류")), store).post(
        "/api/queries", json={"question": "q"}
    )
    assert response.status_code == 200 and response.json()["state"] == state
    assert response.json()["answer_scope"] is None  # 답이 없으면 범위도 없다
    assert store.records[0].error_code == code


@pytest.mark.parametrize("failure", [None, AgentFailure("tool_error", "합성 오류")])
def test_agent_run_log_is_saved_with_agent_question(failure):
    # 확장 계획기(ExtAgent)의 시도별 기록은 성공·실패 모두 run_log 에 더한다
    store, agent = FakeStore(), FakeAgent(result=ANSWER, failure=failure)
    agent.run_log = {"planner": "llm", "attempts": [{"source": "tool_calls"}]}
    assert client(agent, store).post("/api/queries", json={"question": "q"}).status_code == 200
    assert store.records[0].run_log == {"agent_question": "q", **agent.run_log}


def test_answer_question_is_user_original_not_agent_sentence():
    # ai 에는 [조건] 줄을 붙여 넘기지만, 저장·응답하는 06 답의 question 은 사용자가 쓴 원문이다(스크랩 제목에 쓰임)
    store = FakeStore()

    class EchoAgent(FakeAgent):
        def ask(self, query_id, question):
            self.questions.append(question)
            return {**ANSWER, "question": question}

    agent = EchoAgent()
    body = {"question": "합성 질의", "scope": {"facility_ids": ["XA-PV01"], "period": {"start": "2025-01-01", "end": "2025-01-31"}}}  # fmt: skip
    out = client(agent, store).post("/api/queries", json=body).json()
    assert agent.questions[0].startswith("[조건]")
    assert out["answer"]["question"] == "합성 질의" and store.records[0].answer["question"] == "합성 질의"
    assert store.records[0].run_log["agent_question"] == agent.questions[0]


def test_input_errors_use_error_shape_and_are_not_saved():
    store = FakeStore()
    c = client(FakeAgent(result=ANSWER), store)
    refs = [{"type": "alarm", "id": f"A-{n}"} for n in range(4)]
    too_many = c.post("/api/queries", json={"question": "q", "references": refs})
    assert too_many.status_code == 422 and too_many.json()["detail"]["error_code"] == "too_many_references"
    empty = c.post("/api/queries", json={"question": ""})  # pydantic 검증도 같은 모양
    assert empty.status_code == 422 and empty.json()["detail"]["error_code"] == "bad_request"
    assert store.records == []


def test_ask_without_db_is_503():
    response = client(FakeAgent(result=ANSWER), None).post("/api/queries", json={"question": "q"})
    assert response.status_code == 503 and response.json()["detail"]["error_code"] == "history_disabled"


def test_get_query_and_not_found():
    store = FakeStore()
    c = client(FakeAgent(result=ANSWER), store)
    query_id = c.post("/api/queries", json={"question": "q", "references": [{"type": "alarm", "id": "A"}]}).json()[
        "query_id"
    ]
    again = c.get(f"/api/queries/{query_id}").json()
    assert again["query_id"] == query_id and again["references"][0]["id"] == "A"
    assert c.get("/api/queries/missing").status_code == 404


def test_recent_queries_mine_by_default():
    store = FakeStore()
    client(FakeAgent(result=ANSWER), store, OTHER).post("/api/queries", json={"question": "남의 질문"})
    mine = client(FakeAgent(result=ANSWER), store)
    mine.post("/api/queries", json={"question": "내 질문"})
    items = mine.get("/api/queries").json()["items"]
    assert [i["question"] for i in items] == ["내 질문"] and items[0]["answer_summary"] == "합성 요약"
    everyone = mine.get("/api/queries", params={"mine": "false", "limit": 4}).json()["items"]
    assert [i["question"] for i in everyone] == ["내 질문", "남의 질문"]


class ContextCatalog:
    def alert_detail(self, alert_id):
        if alert_id != "A-1":
            from watt_be.catalog import AlertNotFound

            raise AlertNotFound(alert_id)
        return "load-x", {"type_label": "합성 유형", "facility": {"id": "XA-PV01"},
                          "period": {"start": "2025-01-05", "end": "2025-01-07"}}  # fmt: skip


class ContextDocs:
    def get(self, number):
        from watt_be.documents import StoredDocument

        if number != 3:
            return None
        return StoredDocument(3, "question", "scrap", None, "t", 7, "가", None, False, datetime(2026, 1, 1, tzinfo=UTC),
                              body={"figures": [{"facility_id": "XB-PV02", "period_start": "2025-02-01",
                                                 "period_end": "2025-02-28"}]})  # fmt: skip

    def titles(self, ids):
        return {}


def test_references_are_sent_as_conditions_and_recorded():
    from watt_be.api_common import get_catalog, get_documents

    store, agent = FakeStore(), FakeAgent(result=ANSWER)
    app = create_app()
    overrides = {get_agent: agent, get_store: store, get_current_user: ME, get_catalog: ContextCatalog(),
                 get_documents: ContextDocs()}  # fmt: skip
    for dep, value in overrides.items():
        app.dependency_overrides[dep] = (lambda v: lambda: v)(value)
    refs = [{"type": "alarm", "id": "A-1"}, {"type": "scrap", "id": "doc_3"}, {"type": "alarm", "id": "missing"}]
    response = TestClient(app).post("/api/queries", json={"question": "합성 질의", "references": refs})
    assert response.status_code == 200
    assert agent.questions[0].splitlines() == [
        "[참고] 알림 발전량 · 설비 XA-PV01 · 기간 2025-01-05~2025-01-07",  # 유형 이름 대신 지표 이름
        "[참고] 스크랩 · 설비 XB-PV02 · 기간 2025-02-01~2025-02-28",
        "[참고] 알림 missing",
        "합성 질의",
    ]
    assert store.records[0].run_log == {"agent_question": agent.questions[0]}
    assert store.records[0].question == "합성 질의"  # 이력의 질문은 원문


SEVERAL = [{"facility_id": "ALL", "period_start": "2025-07-01", "period_end": "2025-07-31"}]


class SeveralDocs:
    """설비 2기 이상을 다룬 질문 스크랩(figures 에 ALL). doc_4 는 조건으로 물은 질의, doc_5 는 질문 글에만 설비를 쓴 질의."""

    def get(self, number):
        from watt_be.documents import StoredDocument

        query = {4: "q-scoped", 5: "q-free"}.get(number)
        if query is None:
            return None
        return StoredDocument(number, "question", "scrap", None, "t", 7, "가", None, False,
                              datetime(2026, 1, 1, tzinfo=UTC), source={"type": "queries", "query_ids": [query]},
                              body={"figures": SEVERAL})  # fmt: skip

    def titles(self, ids):
        return {}


def several_client(agent, store):
    from watt_be.api_common import get_catalog, get_documents

    app = create_app()
    overrides = {get_agent: agent, get_store: store, get_current_user: ME, get_catalog: None,
                 get_documents: SeveralDocs()}  # fmt: skip
    for dep, value in overrides.items():
        app.dependency_overrides[dep] = (lambda v: lambda: v)(value)
    return TestClient(app)


def _saved(store, query_id, scope):
    store.save(QaRecord(query_id, "이전 질의", ME, "dev", "0.1", 1, "none", answer={"figures": SEVERAL}, scope=scope))


def test_question_scrap_reference_uses_saved_scope_facilities():
    store, agent = FakeStore(), FakeAgent(result=ANSWER)
    _saved(store, "q-scoped", {"facility_ids": ["XA-PV01", "XC-PV03"],
                               "period": {"start": "2025-07-01", "end": "2025-07-31"}})  # fmt: skip
    response = several_client(agent, store).post(
        "/api/queries", json={"question": "합성 질의", "references": [{"type": "scrap", "id": "doc_4"}]}
    )
    assert response.status_code == 200
    assert agent.questions[0].splitlines()[0] == "[참고] 스크랩 · 설비 XA-PV01, XC-PV03 · 기간 2025-07-01~2025-07-31"


def test_question_scrap_reference_with_unknown_facilities_is_rejected():
    """설비 없이 넘기면 ai 가 전체 설비로 계산한다. 묻지 않고 막는다(이력에도 남기지 않음)."""
    store, agent = FakeStore(), FakeAgent(result=ANSWER)
    _saved(store, "q-free", None)
    response = several_client(agent, store).post(
        "/api/queries", json={"question": "합성 질의", "references": [{"type": "scrap", "id": "doc_5"}]}
    )
    assert response.status_code == 422
    assert response.json()["detail"]["error_code"] == "reference_scope_unknown"
    assert agent.questions == [] and len(store.records) == 1  # 미리 넣은 이전 질의 1건뿐
