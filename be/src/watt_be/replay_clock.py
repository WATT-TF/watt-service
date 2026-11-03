"""리플레이 시계(replay.v_clock)를 읽는다. 데이터 스키마는 읽기만 한다(watt_app 은 replay.v_* 뷰만 읽을 수 있다).

시계 = 현재 세대·가상 기준일·공개 상한(기준일 − 1). 세대를 처음 만든 기준일(reset)은 v_runs 에서 읽는다.
WATT_REPLAY_MODE=on 일 때만 부른다(off 면 basis.NORMAL). 읽지 못하면 ReplayUnavailable → 라우터가 503.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from .db import connect
from .settings import DBSettings


class ReplayUnavailable(Exception):
    """replay 가 설치되지 않았거나 세대가 없다(reset 전)."""


@dataclass(frozen=True)
class ReplayClock:
    generation: int
    as_of_date: date
    public_until: date
    updated_at: datetime
    reset_as_of: date | None  # 이 세대를 만든 reset 의 기준일


class ReplayClockSource(Protocol):
    def clock(self) -> ReplayClock: ...


_CLOCK = """
SELECT c.replay_generation, c.as_of_date, c.public_until, c.updated_at,
       (SELECT r.target_as_of FROM replay.v_runs r
         WHERE r.generation = c.replay_generation AND r.kind = 'reset' ORDER BY r.run_id LIMIT 1)
  FROM replay.v_clock c
"""


class PgReplayClock:
    def __init__(self, db: DBSettings) -> None:
        self._db = db

    def clock(self) -> ReplayClock:
        try:
            with connect(self._db) as conn:
                row = conn.execute(_CLOCK).fetchone()
        except Exception as exc:  # 스키마 없음·권한 없음·접속 실패
            raise ReplayUnavailable(f"리플레이 시계를 읽지 못했습니다: {type(exc).__name__}") from exc
        if row is None or row[0] is None:
            raise ReplayUnavailable("리플레이 세대가 없습니다(reset 전)")
        return ReplayClock(int(row[0]), row[1], row[2], row[3], row[4])
