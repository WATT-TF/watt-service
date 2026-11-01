"""설비 목록(C2)과 상태(ST1). 데이터 영역은 서비스 적재(pipeline.active_load)에서 읽기만 한다."""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from . import basis
from .api_common import ErrorBody, get_catalog, get_current_user, http_error
from .catalog import DataCatalog, LatestDates, LoadNotAvailable
from .users import User

log = logging.getLogger("watt_be")
router = APIRouter(tags=["catalog"])


class FacilityItem(BaseModel):
    facility_id: str
    name: str = Field(description="표시명(예: 보령 #1 태양광)")
    region: str = Field(description="발전본부(원본 값)")
    capacity_kw: float | None = Field(description="공개 상한 날까지 마지막으로 기록된 설비용량(01)")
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


class Status(BaseModel):
    data_basis: DataBasis
    replay: dict[str, Any] | None = Field(description="리플레이 상태. 일반 모드면 null")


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
    summary="설비 목록(설비 체크박스·칩)",
)
def facilities(
    catalog: Annotated[DataCatalog | None, Depends(get_catalog)],
    _user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    rows = _read(_require(catalog).facilities, basis.PUBLIC_UNTIL)
    items = [
        {
            "facility_id": f.facility_id,
            "name": f.name,
            "region": f.region,
            "capacity_kw": f.capacity_kw,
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
    _user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    latest: LatestDates | None = None
    if catalog is not None:
        latest = _read(catalog.latest_dates, basis.PUBLIC_UNTIL)
    return {"data_basis": basis.normal_basis(latest), "replay": None}
