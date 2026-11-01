"""사용자 목록(DB app.users). 표 정의는 infra/db/app_schema.sql, 관리는 make user-add·user-disable.

api(watt_app)는 읽기만 한다. 비밀번호 해시는 로그인 확인에만 쓰고 밖으로 내보내지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .db import connect
from .settings import DBSettings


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

    def ping(self) -> None:
        with connect(self._db) as conn:
            conn.execute("SELECT 1 FROM app.users LIMIT 0")
