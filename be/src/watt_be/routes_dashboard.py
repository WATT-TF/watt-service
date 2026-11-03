"""홈 요약 API(BE 전달 자료 9-1절, contract/dashboard_summary_fake.json). 전일 SMP·기상 카드.
숫자·전날 대비·최고·최저·자료 없음 사유는 data `get_dashboard_summary` 결과 그대로다(be 는 계산하지 않음).
모드는 be 시계를 따른다: 리플레이(on)면 replay 뷰, 비상 경로(off)면 서비스 적재(provided.*).
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from . import basis
from .api_common import ErrorBody, get_catalog, get_clock, get_current_user, http_error
from .catalog import DashboardRequestError, DataCatalog, LoadNotAvailable, ReplayNotInitialized
from .users import User

log = logging.getLogger(__name__)
router = APIRouter(tags=["dashboard"])


class SummaryBasis(BaseModel):
    mode: Literal["replay", "normal"]
    as_of_date: str
    public_until: str = Field(description="볼 수 있는 마지막 날(기준일 − 1)")
    replay_generation: int | None


class CardSource(BaseModel):
    mode: Literal["replay", "normal"]
    replay_generation: int | None
    load_id: str | None = Field(description="비상 경로(normal)에서 읽은 적재. 리플레이면 null")
    public_until: str
    cap_applied: bool


class SmpValue(BaseModel):
    value: float | None
    column: str = Field(description="03 원본 열 이름")


class SmpPrev(BaseModel):
    date: str
    weekday_avg: float
    diff: float = Field(description="당일 − 전날 주간평균(반올림 안 함)")


class SmpExtreme(BaseModel):
    value: float
    hours: list[int] = Field(description="그 값이 나온 정산시간(1~24, 구간이 끝나는 시각)")


class SmpHour(BaseModel):
    hour: int = Field(description="정산시간 1~24")
    value: float


class SmpCard(BaseModel):
    status: Literal["ok", "no_data"]
    date: str
    reason: str | None = Field(default=None, description="no_data 일 때 사유(no_row)")
    region: str | None = None
    unit: str | None = None
    weekday_avg: SmpValue | None = None
    kpx_weighted: SmpValue | None = None
    prev: SmpPrev | None = Field(default=None, description="전날 자료가 없으면 null")
    max: SmpExtreme | None = None
    min: SmpExtreme | None = None
    hourly: list[SmpHour] | None = None
    source: CardSource


class WeatherField(BaseModel):
    value: float | None
    reason: str | None = Field(description="값이 없을 때만: before_observation | missing. 0으로 채우지 않는다")


class WeatherSupplement(BaseModel):
    id: str = Field(description="보완 자료 판(예: kma-asos235-2026-v1)")
    label: str = Field(description="화면 표시 글자. 제공 데이터가 아님을 밝힌다")
    source: str
    rule: str = Field(description="일 집계 규칙(제공 02와 같은 규칙)")
    observed_hours: int | None = Field(description="그날 묶은 시간 수(24 미만이면 빠진 시간이 있음)")
    missing_hours: list[str] = Field(description="API 응답에 없던 시각(HH)")


class WeatherCard(BaseModel):
    status: Literal["ok", "no_data"]
    date: str
    station: str
    last_available: str | None = Field(description="공개 상한 이하 마지막 기상 자료일")
    reason: str | None = Field(description="no_data 사유(NO_WEATHER_2026 | no_row). ok 면 null")
    fields: dict[str, WeatherField] | None = Field(
        description="avg_temp_c·max_temp_c·min_temp_c·rain_mm·sunshine_hr·irradiance_mj. no_data 면 null"
    )
    supplement: WeatherSupplement | None = Field(
        default=None,
        description="2026년 기상청 API 보완값이면 출처(DEC-20261103-01). 제공 02 값·자료 없음이면 null. 홈 카드 전용",
    )
    source: CardSource


class DashboardSummary(BaseModel):
    data_basis: SummaryBasis
    requested_date: str
    calc_version: str
    smp: SmpCard
    weather: WeatherCard


@router.get(
    "/api/dashboard/summary",
    response_model=DashboardSummary,
    responses={code: {"model": ErrorBody} for code in (401, 422, 503)},
    summary="홈 요약: 전일 SMP·기상 카드(날짜 생략 = 공개 상한). 자료 없음은 카드별 status=no_data",
)
def dashboard_summary(
    catalog: Annotated[DataCatalog | None, Depends(get_catalog)],
    clock: Annotated[basis.Clock, Depends(get_clock)],
    _user: Annotated[User, Depends(get_current_user)],
    day: Annotated[date | None, Query(alias="date", description="YYYY-MM-DD, 공개 상한 이하")] = None,
) -> dict[str, Any]:
    if catalog is None:
        raise http_error(503, "data_disabled", "DB 설정 없음")
    try:
        return catalog.dashboard_summary(clock.mode, day)
    except DashboardRequestError as exc:
        raise http_error(422, exc.code, str(exc)) from exc
    except ReplayNotInitialized as exc:
        raise http_error(503, "replay_unavailable", str(exc)) from exc
    except LoadNotAvailable as exc:
        raise http_error(503, "load_unavailable", str(exc)) from exc
    except Exception as exc:
        log.exception("홈 요약 조회 실패")
        raise http_error(503, "data_unavailable", "홈 요약 조회 실패") from exc
