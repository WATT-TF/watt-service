import time
from types import SimpleNamespace

import pytest

from watt_be import sessions
from watt_be.auth import AuthError, current_user, login, register
from watt_be.login_limit import LoginLimiter
from watt_be.passwords import hash_password
from watt_be.settings import AuthSettings
from watt_be.users import Credential, LoginTaken, User

SECRET = "s" * 32
SESSION = AuthSettings(mode="session", session_secret=SECRET, session_hours=8, cookie_secure=False, dev_user="")
USER = User(1, "syn-user", "합성 사용자", "합성팀")
HASH = hash_password("syn-password")


class FakeUsers:
    def __init__(self, version=1, active=True, fail=False):
        self.version, self.active, self.fail = version, active, fail
        self.added = {}  # 공개 가입으로 만든 사용자: login_id → Credential

    def find_credential(self, login_id):
        if self.fail:
            raise OSError("db down")
        if login_id in self.added:
            return self.added[login_id]
        return Credential(USER, HASH, self.version) if login_id == USER.login_id and self.active else None

    def find_session_user(self, user_id, session_version):
        for c in self.added.values():
            if c.user.id == user_id and c.session_version == session_version:
                return c.user
        ok = user_id == USER.id and session_version == self.version and self.active
        return USER if ok else None

    def add(self, login_id, name, team, password_hash):
        if self.fail:
            raise OSError("db down")
        if login_id == USER.login_id or login_id in self.added:
            raise LoginTaken(login_id)
        user = User(100 + len(self.added), login_id, name, team)
        self.added[login_id] = Credential(user, password_hash, 1)
        return user

    def find_active(self, login_id):
        return USER if login_id == USER.login_id and self.active else None

    def ping(self):
        pass


def _status(fn, *args):
    with pytest.raises(AuthError) as err:
        fn(*args)
    return err.value.status


def test_login_then_cookie_identifies_user():
    users = FakeUsers()
    user, token = login("syn-user", "syn-password", SESSION, users, LoginLimiter())
    assert user == USER and current_user(token, SESSION, users) == USER


def test_wrong_password_and_unknown_user_look_the_same():
    users = FakeUsers()
    for login_id, password in [("syn-user", "nope-nope"), ("nobody", "syn-password")]:
        with pytest.raises(AuthError) as err:
            login(login_id, password, SESSION, users, LoginLimiter())
        assert (err.value.status, err.value.code) == (401, "invalid_credentials")


def test_disabled_user_cannot_login_or_reuse_cookie():
    _, token = login("syn-user", "syn-password", SESSION, FakeUsers(), LoginLimiter())
    assert _status(login, "syn-user", "syn-password", SESSION, FakeUsers(active=False), LoginLimiter()) == 401
    assert _status(current_user, token, SESSION, FakeUsers(active=False)) == 401


def test_password_change_invalidates_old_cookie():
    _, token = login("syn-user", "syn-password", SESSION, FakeUsers(version=1), LoginLimiter())
    assert _status(current_user, token, SESSION, FakeUsers(version=2)) == 401


def test_too_many_failures_are_blocked():
    limiter, users = LoginLimiter(max_failures=3), FakeUsers()
    for _ in range(3):
        _status(login, "syn-user", "nope-nope", SESSION, users, limiter)
    with pytest.raises(AuthError) as err:
        login("syn-user", "syn-password", SESSION, users, limiter)
    assert err.value.status == 429 and 0 < err.value.retry_after_s <= 60


def test_lock_does_not_grow_when_wall_clock_goes_back(monkeypatch):
    wall = [1000.0]  # 부를 때마다 2초씩 뒤로 가는 벽시계(WSL 시계 맞춤 같은 경우)

    def going_back():
        wall[0] -= 2
        return wall[0]

    monkeypatch.setattr("watt_be.auth.time", SimpleNamespace(time=going_back, monotonic=time.monotonic))
    limiter, users = LoginLimiter(max_failures=3), FakeUsers()
    for _ in range(3):
        _status(login, "syn-user", "nope-nope", SESSION, users, limiter)
    with pytest.raises(AuthError) as err:
        login("syn-user", "syn-password", SESSION, users, limiter)
    assert 0 < err.value.retry_after_s <= 60


def test_missing_tampered_or_foreign_cookie_is_401():
    users = FakeUsers()
    _, token = login("syn-user", "syn-password", SESSION, users, LoginLimiter())
    body, sig = token.split(".")
    other = AuthSettings(mode="session", session_secret="t" * 32, session_hours=8, cookie_secure=False, dev_user="")
    for bad, settings in [(None, SESSION), ("", SESSION), (f"{body}.x{sig[1:]}", SESSION), (token, other)]:
        assert _status(current_user, bad, settings, users) == 401


def test_expired_cookie_is_401():
    claims = sessions.SessionClaims(USER.id, 1, int(time.time()) - 1)
    assert _status(current_user, sessions.issue(claims, SECRET), SESSION, FakeUsers()) == 401


def test_store_failure_is_503():
    assert _status(login, "syn-user", "syn-password", SESSION, FakeUsers(fail=True), LoginLimiter()) == 503


def test_dev_mode_uses_dev_user():
    dev = AuthSettings(mode="dev", session_secret="", session_hours=8, cookie_secure=False, dev_user="syn-user")
    assert current_user(None, dev, FakeUsers()) == USER
    assert current_user(None, dev, None) == User(None, "syn-user", "syn-user", None)


def _register(users, login_id="syn-new", auth=SESSION, limiter=None, client="10.0.0.1"):
    return register(login_id, "새 사용자", None, "syn-password-2", auth, users, limiter or LoginLimiter(), client)


def test_register_creates_user_and_logs_in():
    users = FakeUsers()
    user, token = _register(users)
    assert user.login_id == "syn-new" and current_user(token, SESSION, users) == user
    assert login("syn-new", "syn-password-2", SESSION, users, LoginLimiter())[0] == user  # 같은 비밀번호로 다시 로그인


def test_register_existing_login_id_is_409():
    assert _status(_register, FakeUsers(), USER.login_id) == 409


def test_register_is_off_in_dev_mode():
    dev = AuthSettings(mode="dev", session_secret="", session_hours=8, cookie_secure=False, dev_user="syn-user")
    users = FakeUsers()
    assert _status(_register, users, "syn-new", dev) == 404 and not users.added


def test_register_attempts_are_limited_per_client():
    users, limiter = FakeUsers(), LoginLimiter(max_failures=2)
    _register(users, "syn-a", limiter=limiter)
    _status(_register, users, USER.login_id, SESSION, limiter)  # 실패한 시도도 센다
    assert _status(_register, users, "syn-b", SESSION, limiter) == 429
    assert _register(users, "syn-b", limiter=limiter, client="10.0.0.2")[0].login_id == "syn-b"  # 다른 주소는 따로


def test_register_store_failure_is_503():
    assert _status(_register, FakeUsers(fail=True)) == 503
