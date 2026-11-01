"""자료 기준(data_basis: 지금 시계)과 응답이 읽은 곳(data_scope). 화면 API 명세 v2.1 1-4절.

일반 모드는 기준일이 고정이다: 공개 상한 = 제공 데이터 마지막 날(watt_data SUPPORTED_END), 기준일 = 그다음 날.
리플레이 모드(replay.v_clock)는 공용 replay 설치(11/03) 뒤 붙인다. 그 전에는 늘 일반 모드다.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START

from .catalog import LatestDates

if TYPE_CHECKING:
    from .catalog import DataCatalog

log = logging.getLogger("watt_be")

PUBLIC_UNTIL: date = SUPPORTED_END
DATA_START: date = SUPPORTED_START  # 조회 하한(제공 데이터 첫날)
AS_OF_DATE: date = SUPPORTED_END + timedelta(days=1)


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None


def normal_basis(latest: LatestDates | None) -> dict[str, Any]:
    """일반 모드 data_basis. latest 가 없으면(DB 없음·적재 미지정) 지표별 마지막 날은 null."""
    dates = {"generation": None, "smp": None, "weather": None}
    if latest is not None:
        dates = {"generation": _iso(latest.generation), "smp": _iso(latest.smp), "weather": _iso(latest.weather)}
    return {
        "mode": "normal",
        "as_of_date": AS_OF_DATE.isoformat(),
        "public_until": PUBLIC_UNTIL.isoformat(),
        "replay_generation": None,
        "latest_data_dates": dates,
    }


def current_basis(catalog: DataCatalog | None) -> dict[str, Any]:
    """문서를 만들 때 남길 data_basis. 지표별 날짜 조회가 실패해도 그 날짜만 비우고 문서 저장은 막지 않는다."""
    latest = None
    if catalog is not None:
        try:
            latest = catalog.latest_dates(PUBLIC_UNTIL)
        except Exception:
            log.exception("자료 기준 조회 실패")
    return normal_basis(latest)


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
