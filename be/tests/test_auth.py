import time

import pytest

from watt_be import sessions
from watt_be.auth import AuthError, current_user, login
from watt_be.login_limit import LoginLimiter
from watt_be.passwords import hash_password
from watt_be.settings import AuthSettings
from watt_be.users import Credential, User

SECRET = "s" * 32
SESSION = AuthSettings(mode="session", session_secret=SECRET, session_hours=8, cookie_secure=False, dev_user="")
USER = User(1, "syn-user", "합성 사용자", "합성팀")
HASH = hash_password("syn-password")


class FakeUsers:
    def __init__(self, version=1, active=True, fail=False):
        self.version, self.active, self.fail = version, active, fail

    def find_credential(self, login_id):
        if self.fail:
            raise OSError("db down")
        return Credential(USER, HASH, self.version) if login_id == USER.login_id and self.active else None

    def find_session_user(self, user_id, session_version):
        ok = user_id == USER.id and session_version == self.version and self.active
        return USER if ok else None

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
