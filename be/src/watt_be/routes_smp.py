"""SMP 현황 API(화면 명세 S1, BE 전달 자료 9-3절, contract/smp_overview_fake.json). 기간 SMP 요약·추이·정산시간별·추정 정산액.
숫자·최고·최저·전년 비교·자료 없음 사유는 data `get_smp_overview` 결과 그대로다(be 는 계산하지 않음).
모드는 be 시계를 따른다: 리플레이(on)면 replay 뷰, 비상 경로(off)면 서비스 적재(provided.*). 홈 요약과 같다.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from . import basis
from .api_common import ErrorBody, get_catalog, get_clock, get_current_user, http_error
from .catalog import DataCatalog, LoadNotAvailable, ReplayNotInitialized, SmpOverviewRequestError
from .routes_dashboard import CardSource, SummaryBasis
from .users import User

log = logging.getLogger(__name__)
router = APIRouter(tags=["smp"])

SmpKind = Literal["weekday_avg", "kpx_weighted", "simple_avg", "max", "min"]


class SmpRequest(BaseModel):
    smp_kind: SmpKind
    column: str = Field(description="smp_kind 에 해당하는 03 원본 열 이름")
    start: str = Field(description="실제로 쓴 시작일(생략했으면 끝날이 든 달 1일)")
    end: str = Field(description="실제로 쓴 끝날(둘 다 생략했으면 최근 완료월 말일, 시작만 줬으면 공개 상한)")
    facility_ids: list[str] | None = Field(description="추정 정산액 대상 설비. null = 전체")


class SmpDayExtreme(BaseModel):
    value: float
    date: str = Field(description="그 값이 나온 날(동률이면 가장 이른 날)")
    tie: bool = Field(description="같은 값의 날이 더 있음")


class SmpSummary(BaseModel):
    mean: float = Field(description="기간 평균(날짜 단순평균, 반올림 안 함)")
    high: SmpDayExtreme
    low: SmpDayExtreme
    observed_days: int
    missing_days: int = Field(description="기간 안에서 값이 없는 날(0으로 채우지 않음)")


class SmpYoy(BaseModel):
    status: Literal["ok", "no_data"]
    reason: str | None = Field(description="no_data 사유: no_prev | no_current | prev_incomplete(전년 기간에 빈 날)")
    start: str = Field(description="전년 같은 기간 시작(1년 전 같은 날)")
    end: str = Field(description="전년 같은 기간 끝(조회 끝날이 그달 말일이면 전년 그달 말일, 윤년 2/29 포함)")
    observed_days: int
    mean: float | None
    change_pct: float | None = Field(description="(기간 평균 − 전년 평균) / 전년 평균 × 100")


class SmpDay(BaseModel):
    date: str
    value: float


class SmpRankedDay(BaseModel):
    rank: int
    date: str
    value: float


class SmpMonth(BaseModel):
    month: str = Field(description="YYYY-MM. 기간 양끝 달은 기간 안의 날만")
    mean: float
    max: float = Field(description="그 달 일별 값 중 최고(03 SMP_최대 열이 아님)")
    min: float
    observed_days: int
    change_pct: float | None = Field(
        description="그 달과 앞 달이 모두 조회 기간 안에 한 달 전체로 들어올 때만 앞 달 평균 대비(%)"
    )


class SmpHourMean(BaseModel):
    hour: int = Field(description="정산시간 1~24(구간이 끝나는 시각)")
    mean: float
    days: int


class SettlementBasis(BaseModel):
    smp_column: str
    label: str = Field(description="화면이 추정 정산액 옆에 고정할 문구")


class SmpSettlement(BaseModel):
    status: Literal["ok", "no_data"]
    total_won: float | None = Field(description="일별 발전량 × 그날 주간평균 SMP 합(smp_kind 와 무관, 반올림 안 함)")
    facility_ids: list[str] | None
    observed_days: int = Field(description="발전량과 SMP가 모두 있어 계산에 쓴 날")
    smp_missing_days: int = Field(description="발전량은 있으나 SMP가 없어 뺀 날")
    blank_generation_rows: int = Field(description="발전량 값이 빈 설비·일 행(0으로 치지 않음)")
    settlement_basis: SettlementBasis


class SmpOverview(BaseModel):
    data_basis: SummaryBasis
    calc_version: str
    request: SmpRequest
    status: Literal["ok", "no_data"]
    reason: str | None = Field(description="no_data 사유(no_row). ok 면 null")
    unit: str
    summary: SmpSummary | None
    yoy: SmpYoy
    daily: list[SmpDay]
    prev_daily: list[SmpDay] = Field(description="전년 같은 기간 일별 값(차트 비교선)")
    monthly: list[SmpMonth]
    top5: list[SmpRankedDay]
    bottom5: list[SmpRankedDay]
    hourly: list[SmpHourMean] = Field(description="시간별 SMP 열 평균이라 smp_kind 와 무관")
    settlement: SmpSettlement
    source: CardSource


@router.get(
    "/api/smp/overview",
    response_model=SmpOverview,
    responses={code: {"model": ErrorBody} for code in (401, 422, 503)},
    summary="SMP 현황: 기간 요약·전년 비교·일별·월별·상하위 5일·정산시간별 평균·추정 정산액(기간 생략 = 최근 완료월)",
)
def smp_overview(
    catalog: Annotated[DataCatalog | None, Depends(get_catalog)],
    clock: Annotated[basis.Clock, Depends(get_clock)],
    _user: Annotated[User, Depends(get_current_user)],
    smp_kind: Annotated[SmpKind, Query(description="요약·추이에 쓸 SMP 종류")] = "weekday_avg",
    start: Annotated[
        date | None, Query(description="YYYY-MM-DD, 제공 데이터 시작(2023-11-01) 이후. 생략 = 끝날이 든 달 1일")
    ] = None,
    end: Annotated[date | None, Query(description="YYYY-MM-DD, 공개 상한 이하. 둘 다 생략 = 최근 완료월")] = None,
    facility_ids: Annotated[list[str] | None, Query(description="추정 정산액 대상(반복). 생략 = 전체")] = None,
) -> dict[str, Any]:
    if catalog is None:
        raise http_error(503, "data_disabled", "DB 설정 없음")
    try:
        return catalog.smp_overview(clock.mode, smp_kind, start, end, facility_ids)
    except SmpOverviewRequestError as exc:
        raise http_error(422, exc.code, str(exc)) from exc
    except ReplayNotInitialized as exc:
        raise http_error(503, "replay_unavailable", str(exc)) from exc
    except LoadNotAvailable as exc:
        raise http_error(503, "load_unavailable", str(exc)) from exc
    except Exception as exc:
        log.exception("SMP 현황 조회 실패")
        raise http_error(503, "data_unavailable", "SMP 현황 조회 실패") from exc
