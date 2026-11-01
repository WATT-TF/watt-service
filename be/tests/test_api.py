import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from watt_be.app import create_app, get_agent, get_current_user  # noqa: E402
from watt_be.ports import AgentFailure  # noqa: E402
from watt_be.users import User  # noqa: E402
from watt_contracts import schema_errors  # noqa: E402
from watt_data.paths import find_data_dir  # noqa: E402


class FakeAgent:
    def __init__(self, result=None, failure=None):
        self.result, self.failure, self.calls = result, failure, []

    def ask(self, query_id, question):
        self.calls.append((query_id, question))
        if self.failure:
            raise self.failure
        return self.result


USER = User(None, "syn-user", "합성 사용자", None)


def logged_in_app():
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: USER
    return app


def client_with(agent):
    app = logged_in_app()
    app.dependency_overrides[get_agent] = lambda: agent
    return TestClient(app)


def test_health():
    response = TestClient(create_app()).get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ask_passes_question_and_generates_query_id():
    agent = FakeAgent(result={"status": "answered"})
    response = client_with(agent).post("/api/ask", json={"question": "합성 질의"})
    assert response.status_code == 200
    ((query_id, question),) = agent.calls
    assert question == "합성 질의" and len(query_id) == 36


def test_agent_failure_maps_to_http_status():
    agent = FakeAgent(failure=AgentFailure("not_implemented", "미구현"))
    response = client_with(agent).post("/api/ask", json={"question": "합성 질의"})
    assert response.status_code == 501
    assert response.json()["detail"]["error_code"] == "not_implemented"


def test_invalid_query_id_is_rejected():
    response = client_with(FakeAgent(result={})).post("/api/ask", json={"question": "q", "query_id": "../x"})
    assert response.status_code == 422


@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_out_of_scope_question_is_refused_in_process():
    # REC 는 제공 범위 밖이라 refused 로 끝난다(분기 대상 질문이 아니라 범위 규칙 확인).
    # P1-A04부터 거부도 refuse 도구(대안을 제공 데이터에서 만든다)를 거치므로 제공 원본이 필요하다.
    response = TestClient(logged_in_app()).post("/api/ask", json={"question": "REC 알려줘", "query_id": "syn-1"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "refused" and schema_errors(body) == []


@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_in_process_answer_matches_schema():
    response = TestClient(logged_in_app()).post(
        "/api/ask", json={"question": "2025년 7월 보령 3호기 발전량 합계를 알려줘", "query_id": "syn-2"}
    )
    assert response.status_code == 200
    assert schema_errors(response.json()) == []
