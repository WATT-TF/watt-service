"""설비 목록(C2)과 상태(ST1). 데이터 영역은 서비스 적재(pipeline.active_load)에서 읽기만 한다."""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from . import basis
from .api_common import ErrorBody, get_catalog, get_clock, get_current_user, get_replay_state, http_error
from .catalog import DataCatalog, LatestDates, LoadNotAvailable
from .replay_clock import ReplayClock
from .users import User

log = logging.getLogger("watt_be")
router = APIRouter(tags=["catalog"])


class FacilityItem(BaseModel):
    facility_id: str
    name: str = Field(description="표시명(예: 보령 #1 태양광)")
    region: str = Field(description="발전본부(원본 값)")
    capacity_kw: float | None = Field(description="공개 상한 날까지 마지막으로 기록된 설비용량(01)")
    capacity_record_date: str | None = Field(
        description="용량을 기록한 날(공개 상한 이하 마지막 기록, 없으면 첫 기록일)"
    )
    data_start: str | None = Field(description="공개 상한까지 발전량 행이 있는 첫날")
    data_end: str | None


class FacilityList(BaseModel):
    items: list[FacilityItem]


class LatestDataDates(BaseModel):
    generation: str | None
    smp: str | None
    weather: str | None


class DataBasis(BaseModel):
    mode: str = Field(description="normal | replay")
    as_of_date: str
    public_until: str = Field(description="볼 수 있는 마지막 날(기준일 − 1)")
    replay_generation: int | None
    latest_data_dates: LatestDataDates


class ReplayState(BaseModel):
    generation: int
    as_of_date: str = Field(description="가상 기준일")
    public_until: str = Field(description="공개 상한(기준일 − 1)")
    updated_at: str = Field(description="시계가 마지막으로 움직인 시각")
    reset_as_of: str | None = Field(description="이 세대를 만든 reset 의 기준일")


class Status(BaseModel):
    data_basis: DataBasis
    replay: ReplayState | None = Field(description="리플레이 상태. 일반 모드(WATT_REPLAY_MODE=off)면 null")


def _require(catalog: DataCatalog | None) -> DataCatalog:
    if catalog is None:
        raise http_error(503, "data_disabled", "DB 설정 없음")
    return catalog


def _read(fn, *args):  # noqa: ANN001, ANN202 — 카탈로그 조회 하나를 HTTP 오류로 감싼다
    try:
        return fn(*args)
    except LoadNotAvailable as exc:
        raise http_error(503, "load_unavailable", str(exc)) from exc
    except Exception as exc:
        log.exception("데이터 조회 실패")
        raise http_error(503, "data_unavailable", "데이터 조회 실패") from exc


@router.get(
    "/api/facilities",
    response_model=FacilityList,
    responses={401: {"model": ErrorBody}, 503: {"model": ErrorBody}},
    summary="설비 목록(설비 체크박스·칩). 공개 상한까지 첫 기록이 있는 설비만, 용량은 그날까지 마지막 기록",
)
def facilities(
    catalog: Annotated[DataCatalog | None, Depends(get_catalog)],
    clock: Annotated[basis.Clock, Depends(get_clock)],
    _user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    rows = _read(_require(catalog).facilities, clock.public_until)  # 공개 상한까지 첫 기록이 있는 설비·마지막 용량
    items = [
        {
            "facility_id": f.facility_id,
            "name": f.name,
            "region": f.region,
            "capacity_kw": f.capacity_kw,
            "capacity_record_date": f.capacity_date.isoformat() if f.capacity_date else None,
            "data_start": f.data_start.isoformat() if f.data_start else None,
            "data_end": f.data_end.isoformat() if f.data_end else None,
        }
        for f in rows
    ]
    return {"items": items}


@router.get(
    "/api/status",
    response_model=Status,
    responses={401: {"model": ErrorBody}, 503: {"model": ErrorBody}},
    summary="지금 시계(일반·리플레이, 공개 상한). 1분마다 불러 상태 점을 그린다",
)
def status(
    catalog: Annotated[DataCatalog | None, Depends(get_catalog)],
    replay: Annotated[ReplayClock | None, Depends(get_replay_state)],
    _user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    clock = basis.replay_clock(replay) if replay is not None else basis.NORMAL
    latest: LatestDates | None = None
    if catalog is not None:
        latest = _read(catalog.latest_dates, clock.public_until)
    state = None
    if replay is not None:
        state = {"generation": replay.generation, "as_of_date": replay.as_of_date.isoformat(),
                 "public_until": replay.public_until.isoformat(), "updated_at": replay.updated_at.isoformat(),
                 "reset_as_of": replay.reset_as_of.isoformat() if replay.reset_as_of else None}  # fmt: skip
    return {"data_basis": basis.data_basis(clock, latest), "replay": state}
