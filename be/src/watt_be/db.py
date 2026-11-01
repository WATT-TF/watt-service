"""질의 이력·사용자 DB(app 스키마) 접속. watt_app 계정으로 요청마다 연결을 연다(시연 규모)."""

from __future__ import annotations

from .settings import DBSettings


def connect(db: DBSettings):  # noqa: ANN201 — psycopg.Connection(지연 import)
    import psycopg

    return psycopg.connect(
        host=db.host,
        port=db.port,
        dbname=db.name,
        user=db.user,
        password=db.password,
        connect_timeout=3,
        application_name="watt-api",
    )
