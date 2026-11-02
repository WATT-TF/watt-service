"""자료 기준(data_basis: 지금 시계)과 응답이 읽은 곳(data_scope). 화면 API 명세 v2.1 1-4절.

지금 시계(Clock) = 모드·기준일·공개 상한·리플레이 세대. WATT_REPLAY_MODE 로 고른다(리플레이 통일, 11/01 합의).
- on(리플레이): replay.v_clock 의 세대·가상 기준일, 공개 상한 = 기준일 − 1(replay_clock.py)
- off(비상 경로, 일반 모드): 기준일 고정. 공개 상한 = 제공 데이터 마지막 날(watt_data SUPPORTED_END), 기준일 = 그다음 날
설비 목록·상태·문서 기준·보고서가 이 시계 하나를 쓴다. 질문 답은 core 가 제공 CSV 전체를 읽으므로 상한을 걸지 않는다.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START

from .catalog import LatestDates

if TYPE_CHECKING:
    from .catalog import DataCatalog
    from .replay_clock import ReplayClock

log = logging.getLogger("watt_be")

PUBLIC_UNTIL: date = SUPPORTED_END
DATA_START: date = SUPPORTED_START  # 조회 하한(제공 데이터 첫날)
AS_OF_DATE: date = SUPPORTED_END + timedelta(days=1)


@dataclass(frozen=True)
class Clock:
    mode: str  # normal | replay
    as_of_date: date
    public_until: date
    replay_generation: int | None = None

    @property
    def replay(self) -> bool:
        return self.mode == "replay"


NORMAL = Clock("normal", AS_OF_DATE, PUBLIC_UNTIL)


def replay_clock(clock: ReplayClock) -> Clock:
    return Clock("replay", clock.as_of_date, clock.public_until, clock.generation)


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None


def data_basis(clock: Clock, latest: LatestDates | None) -> dict[str, Any]:
    """data_basis. latest 가 없으면(DB 없음·적재 미지정) 지표별 마지막 날은 null. 지표별 날짜는 공개 상한까지만 센다."""
    dates = {"generation": None, "smp": None, "weather": None}
    if latest is not None:
        dates = {"generation": _iso(latest.generation), "smp": _iso(latest.smp), "weather": _iso(latest.weather)}
    return {
        "mode": clock.mode,
        "as_of_date": clock.as_of_date.isoformat(),
        "public_until": clock.public_until.isoformat(),
        "replay_generation": clock.replay_generation,
        "latest_data_dates": dates,
    }


def current_basis(catalog: DataCatalog | None, clock: Clock = NORMAL) -> dict[str, Any]:
    """지금 시계의 data_basis(문서 저장·알림 화면). 지표별 날짜 조회가 실패해도 그 날짜만 비우고 막지 않는다."""
    latest = None
    if catalog is not None:
        try:
            latest = catalog.latest_dates(clock.public_until)
        except Exception:
            log.exception("자료 기준 조회 실패")
    return data_basis(clock, latest)


def question_scope() -> dict[str, Any]:
    """질문 답의 data_scope. core 는 늘 제공 CSV 전체를 읽는다(상한을 걸지 않음)."""
    return {
        "source": "files",
        "cap_applied": False,
        "data_until": SUPPORTED_END.isoformat(),
        "load_id": None,
        "replay_generation": None,
    }


def db_scope(load_id: str) -> dict[str, Any]:
    """일반 모드 DB 조회의 data_scope. 서비스 적재를 공개 상한까지 읽었다."""
    return {
        "source": "db",
        "cap_applied": True,
        "data_until": PUBLIC_UNTIL.isoformat(),
        "load_id": load_id,
        "replay_generation": None,
    }


def replay_scope(clock: Clock) -> dict[str, Any]:
    """리플레이 뷰 조회의 data_scope. 현재 세대를 공개 상한까지 읽었다."""
    return {
        "source": "replay",
        "cap_applied": True,
        "data_until": clock.public_until.isoformat(),
        "load_id": None,
        "replay_generation": clock.replay_generation,
    }
