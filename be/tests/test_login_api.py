import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from watt_be.app import create_app, get_settings, get_user_store  # noqa: E402
from watt_be.sessions import COOKIE_NAME  # noqa: E402
from watt_be.settings import AuthSettings, load_settings  # noqa: E402

from .test_auth import SESSION, FakeUsers  # noqa: E402


@pytest.fixture
def client():
    app = create_app()
    settings = load_settings()
    app.dependency_overrides[get_settings] = lambda: type(settings)(**{**settings.__dict__, "auth": SESSION})
    users = FakeUsers()  # 요청 사이에 가입한 사용자가 남게 하나를 같이 쓴다
    app.dependency_overrides[get_user_store] = lambda: users
    return TestClient(app)


def test_login_sets_httponly_cookie_and_me_works(client):
    assert client.get("/api/me").status_code == 401
    response = client.post("/api/auth/login", json={"login_id": "syn-user", "password": "syn-password"})
    assert response.status_code == 200 and response.json()["name"] == "합성 사용자"
    cookie = response.headers["set-cookie"]
    assert COOKIE_NAME in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert client.get("/api/me").json()["login_id"] == "syn-user"


def test_wrong_password_is_401_without_cookie(client):
    response = client.post("/api/auth/login", json={"login_id": "syn-user", "password": "nope-nope"})
    assert response.status_code == 401 and "set-cookie" not in response.headers
    assert response.json()["detail"]["error_code"] == "invalid_credentials"


def test_locked_login_is_429_with_retry_after(client):
    for _ in range(5):
        client.post("/api/auth/login", json={"login_id": "syn-user", "password": "nope-nope"})
    response = client.post("/api/auth/login", json={"login_id": "syn-user", "password": "syn-password"})
    detail = response.json()["detail"]
    assert response.status_code == 429 and detail["error_code"] == "too_many_attempts"
    assert 0 < detail["retry_after_s"] <= 60 and response.headers["retry-after"] == str(detail["retry_after_s"])


def test_logout_clears_cookie(client):
    client.post("/api/auth/login", json={"login_id": "syn-user", "password": "syn-password"})
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/me").status_code == 401


def test_ask_requires_login(client):
    assert client.post("/api/ask", json={"question": "q"}).status_code == 401


def test_deps_reports_auth_mode(client):
    assert client.get("/api/health/deps").json()["auth_mode"] == "session"


def test_session_settings_type_is_auth_settings():
    assert isinstance(SESSION, AuthSettings)


def _signup(client, **over):
    body = {"login_id": "syn-new", "name": "  새 사용자 ", "team": " ", "password": "syn-password-2"} | over
    return client.post("/api/auth/register", json=body)


def test_register_sets_cookie_and_me_works(client):
    response = _signup(client)
    assert response.status_code == 201 and COOKIE_NAME in response.headers["set-cookie"]
    assert response.json() == {"login_id": "syn-new", "name": "새 사용자", "team": None}  # 공백은 지우고 빈 소속은 없음
    assert client.get("/api/me").json()["login_id"] == "syn-new"


def test_register_keeps_team_text(client):
    assert _signup(client, team=" 운영팀 ").json()["team"] == "운영팀"


def test_register_duplicate_is_409(client):
    _signup(client)
    response = _signup(client)
    assert response.status_code == 409 and response.json()["detail"]["error_code"] == "login_taken"


@pytest.mark.parametrize(
    "over",
    [{"login_id": "Syn-Upper"}, {"login_id": "a"}, {"login_id": "-syn"}, {"password": "short"}, {"name": "   "},
     {"name": "가" * 41}],
)  # fmt: skip
def test_register_rejects_bad_input(client, over):
    response = _signup(client, **over)
    assert response.status_code == 422 and response.json()["detail"]["error_code"] == "bad_request"
    assert client.get("/api/me").status_code == 401
