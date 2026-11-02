"""사용자 목록(DB app.users). 표 정의는 infra/db/app_schema.sql, 관리는 make user-add·user-disable.

api(watt_app)는 읽기와 공개 가입(새 행 추가, 칸 4개만)만 한다. 이름·소속·활성 여부는 바꾸지 못한다.
비밀번호 해시는 로그인 확인에만 쓰고 밖으로 내보내지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .db import connect
from .settings import DBSettings

LOGIN_ID_PATTERN = r"^[a-z0-9][a-z0-9._-]{1,31}$"  # make user-add(infra/scripts/user_admin.sh)와 같은 규칙


class LoginTaken(Exception):
    """같은 login_id 가 이미 있음(막힌 사용자 포함)."""


@dataclass(frozen=True)
class User:
    """요청한 사람. id 는 DB 없이 개발할 때만 None 이다."""

    id: int | None
    login_id: str
    name: str
    team: str | None


@dataclass(frozen=True)
class Credential:
    user: User
    password_hash: str
    session_version: int


class UserStore(Protocol):
    def find_credential(self, login_id: str) -> Credential | None:
        """로그인할 활성 사용자. 없거나 막혔으면 None."""
        ...

    def find_session_user(self, user_id: int, session_version: int) -> User | None:
        """세션이 가리키는 활성 사용자. 막혔거나 세션 버전이 다르면 None."""
        ...

    def find_active(self, login_id: str) -> User | None: ...

    def add(self, login_id: str, name: str, team: str | None, password_hash: str) -> User:
        """공개 가입. 같은 login_id 가 있으면 LoginTaken. 활성·세션 버전은 표 기본값."""
        ...

    def ping(self) -> None: ...


_USER = "id, login_id, name, team"


class PgUserStore:
    def __init__(self, db: DBSettings) -> None:
        self._db = db

    def find_credential(self, login_id: str) -> Credential | None:
        with connect(self._db) as conn:
            row = conn.execute(
                f"SELECT {_USER}, password_hash, session_version FROM app.users WHERE login_id = %s AND active",
                (login_id,),
            ).fetchone()
        return Credential(User(*row[:4]), row[4], row[5]) if row else None

    def find_session_user(self, user_id: int, session_version: int) -> User | None:
        with connect(self._db) as conn:
            row = conn.execute(
                f"SELECT {_USER} FROM app.users WHERE id = %s AND session_version = %s AND active",
                (user_id, session_version),
            ).fetchone()
        return User(*row) if row else None

    def find_active(self, login_id: str) -> User | None:
        with connect(self._db) as conn:
            row = conn.execute(f"SELECT {_USER} FROM app.users WHERE login_id = %s AND active", (login_id,)).fetchone()
        return User(*row) if row else None

    def add(self, login_id: str, name: str, team: str | None, password_hash: str) -> User:
        from psycopg import errors

        try:
            with connect(self._db) as conn:
                row = conn.execute(
                    f"INSERT INTO app.users (login_id, name, team, password_hash) VALUES (%s, %s, %s, %s) RETURNING {_USER}",
                    (login_id, name, team, password_hash),
                ).fetchone()
        except errors.UniqueViolation as exc:
            raise LoginTaken(login_id) from exc
        return User(*row)

    def ping(self) -> None:
        with connect(self._db) as conn:
            conn.execute("SELECT 1 FROM app.users LIMIT 0")
