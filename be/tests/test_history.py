import os
from datetime import UTC, datetime

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from watt_be.app import HISTORY_HEADER, create_app, get_agent, get_current_user, get_store  # noqa: E402
from watt_be.history import PgHistoryStore, QaRecord, StoredRecord  # noqa: E402
from watt_be.ports import AgentFailure  # noqa: E402
from watt_be.settings import DBSettings  # noqa: E402
from watt_be.users import PgUserStore, User  # noqa: E402

USER = User(7, "syn-user", "합성 사용자", "합성팀")
ANSWER = {"status": "answered", "meta": {"model": "none", "prompt_version": "p0"}, "validation": {"schema_ok": True}}


class FakeAgent:
    def __init__(self, result=None, failure=None):
        self.result, self.failure = result, failure

    def ask(self, query_id, question):
        if self.failure:
            raise self.failure
        return self.result


class FakeStore:
    def __init__(self, fail=False):
        self.records: list[QaRecord] = []
        self.fail = fail

    def save(self, record):
        if self.fail:
            raise OSError("db down")
        self.records.append(record)
        return len(self.records)

    def _row(self, i):
        r = self.records[i - 1]
        return StoredRecord(
            i, datetime(2026, 1, 1, tzinfo=UTC), r.query_id, r.question, r.status, r.error_code,
            r.meta.get("model"), r.ext_llm_model, r.elapsed_ms, r.user.login_id, r.user.name, r.user.team,
            r.auth_method, r.answer,
        )  # fmt: skip

    def recent(self, limit):
        return [self._row(i) for i in range(len(self.records), 0, -1)][:limit]

    def get(self, history_id):
        return self._row(history_id) if 0 < history_id <= len(self.records) else None

    def ping(self):
        if self.fail:
            raise OSError("db down")


def client_with(agent, store):
    app = create_app()
    app.dependency_overrides[get_agent] = lambda: agent
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_current_user] = lambda: USER
    return TestClient(app)


def test_ask_saves_answer_and_returns_history_id():
    store = FakeStore()
    response = client_with(FakeAgent(result=ANSWER), store).post("/api/ask", json={"question": "합성 질의"})
    assert response.status_code == 200 and response.json() == ANSWER
    assert response.headers[HISTORY_HEADER] == "1"
    (record,) = store.records
    assert record.question == "합성 질의" and record.status == "answered" and record.error_code is None
    assert record.user == USER and record.auth_method == "session"


def test_agent_failure_is_saved_with_error_code():
    store = FakeStore()
    agent = FakeAgent(failure=AgentFailure("schema_invalid", "검증 실패"))
    response = client_with(agent, store).post("/api/ask", json={"question": "합성 질의"})
    assert response.status_code == 502
    (record,) = store.records
    assert record.answer is None and record.error_code == "schema_invalid"


def test_answer_is_not_returned_when_history_save_fails():
    response = client_with(FakeAgent(result=ANSWER), FakeStore(fail=True)).post("/api/ask", json={"question": "q"})
    assert response.status_code == 503
    assert response.json()["detail"]["error_code"] == "history_unavailable"


def test_history_list_and_detail():
    client = client_with(FakeAgent(result=ANSWER), FakeStore())
    client.post("/api/ask", json={"question": "첫 질의", "query_id": "syn-1"})
    client.post("/api/ask", json={"question": "둘째 질의", "query_id": "syn-2"})
    items = client.get("/api/history", params={"limit": 1}).json()
    assert [i["query_id"] for i in items] == ["syn-2"] and "answer" not in items[0]
    detail = client.get("/api/history/1").json()
    assert detail["question"] == "첫 질의" and detail["answer"] == ANSWER
    assert (detail["user_login"], detail["user_name"], detail["user_team"]) == ("syn-user", "합성 사용자", "합성팀")
    assert client.get("/api/history/99").status_code == 404


def test_history_disabled_without_db():
    client = client_with(FakeAgent(result=ANSWER), None)
    assert client.post("/api/ask", json={"question": "q"}).status_code == 200
    assert client.get("/api/history").status_code == 503


def test_deps_reports_db_failure():
    body = client_with(FakeAgent(), FakeStore(fail=True)).get("/api/health/deps").json()
    assert body["status"] == "degraded" and body["db"]["status"] == "error"


# 실제 DB 왕복. make db-app-schema·user-add 를 마친 DB 에 watt_app 비밀번호와 등록된 사용자를 줄 때만 돈다
@pytest.mark.skipif(
    not (os.environ.get("WATT_TEST_APP_DB_PASSWORD") and os.environ.get("WATT_TEST_USER_LOGIN")),
    reason="WATT_TEST_APP_DB_PASSWORD·WATT_TEST_USER_LOGIN 없음",
)
def test_pg_store_round_trip():
    env = os.environ
    db = DBSettings(
        host=env.get("WATT_TEST_DB_HOST", "localhost"),
        port=int(env.get("WATT_TEST_DB_PORT", "5432")),
        name=env.get("WATT_TEST_DB_NAME", "watt_local"),
        user="watt_app",
        password=env["WATT_TEST_APP_DB_PASSWORD"],
    )
    user = PgUserStore(db).find_active(env["WATT_TEST_USER_LOGIN"])
    assert user is not None and user.id is not None
    store = PgHistoryStore(db)
    store.ping()
    record = QaRecord(query_id="syn-pg", question="합성 질의", user=user, auth_method="session", answer_schema="v", elapsed_ms=1,
                      ext_llm_model="m", answer=ANSWER)  # fmt: skip
    row = store.get(store.save(record))
    assert row is not None and row.status == "answered" and row.answer == ANSWER and row.model == "none"
    assert row.user_login == user.login_id and row.user_name == user.name
