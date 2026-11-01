"""알림 화면 API(A1 요약·A2 목록·A3 상세). 데이터 쪽 알림을 서비스 적재에서 읽기만 한다.

리플레이 출처(replay.v_alerts)와 새 알림(A9)은 공용 replay 설치 뒤 붙인다. 그 전에는 늘 일반 모드다.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, Field

from . import alarms, basis
from .alarms import AlarmFilter, AlarmInputError
from .api_common import ErrorBody, get_catalog, get_current_user, http_error
from .catalog import AlertFilterError, AlertNotFound, DataCatalog, LoadNotAvailable
from .routes_catalog import DataBasis
from .routes_queries import DataScope
from .users import User

log = logging.getLogger("watt_be")
router = APIRouter(prefix="/api/alarms", tags=["alarms"])
_ERRORS = {code: {"model": ErrorBody} for code in (401, 422, 503)}
_TYPE = Annotated[list[str] | None, Query(description="알림 유형(반복). 목록은 고정하지 않는다")]


class Period(BaseModel):
    start: str
    end: str


class AlarmItem(BaseModel):
    id: str = Field(description="유형-설비ID-시작일")
    type: str
    type_label: str | None
    level: str | None = Field(description="확인 요청 | 정보")
    facility_id: str | None
    facility_name: str | None
    period: Period
    affected_days: int | None
    end_confirmed: bool = Field(description="false 면 '진행 중(다음 날 미공개)'")
    detected_at: str | None = Field(description="일반 모드는 근거 생성 시각(UTC). 알림별 감지 시각이 아니다")
    detection_basis: str = Field(description="evidence_build | replay_reset | replay_advance")
    updated_at: str | None


class AlarmList(BaseModel):
    data_basis: DataBasis
    data_scope: DataScope
    items: list[AlarmItem]
    page: int
    size: int
    total: int
    total_all: int


class TopFacility(BaseModel):
    facility_id: str
    count: int


class AlarmSummary(BaseModel):
    data_basis: DataBasis
    data_scope: DataScope
    total: int
    by_type: dict[str, int]
    by_level: dict[str, int]
    top_facility: TopFacility | None


class AlarmDetail(BaseModel):
    data_basis: DataBasis
    data_scope: DataScope
    alarm: AlarmItem
    note: str | None = Field(description="근거 기준 안내(SOURCE_MISMATCH 등). 없으면 null")
    facility: dict[str, Any]
    affected_dates: list[str] = Field(description="알림에 실제 포함된 날짜(기간 안 모든 날짜가 아닐 수 있음)")
    summary: dict[str, Any] | None
    observed_fact: str | None
    comparison_text: str | None
    next_action: str | None
    detail: dict[str, Any] = Field(
        description="유형별 추가 값(데이터 ALERT_API.md 10절). 지금은 LOW_EFFICIENCY 만 채우고 나머지는 {}"
    )
    daily: list[dict[str, Any]] = Field(description="일별 대조표(제공값 vs 원천 API값). ALERT_API.md daily_evidence")
    sources: list[dict[str, Any]]
    limitations: list[str]
    comparisons: dict[str, Any] = Field(
        description="before_after(전후 7일)·previous_same_length(사건과 같은 길이의 직전 구간, 최대 31일. "
        "실제 길이는 window_days)·peers_same_day(같은 날 다른 설비)"
    )
    recheck: dict[str, Any] | None = Field(description="재점검. 1차는 늘 null(화면 숨김)")
    build_id: str | None
    schema_version: str | None


def _catalog(catalog: DataCatalog | None) -> DataCatalog:
    if catalog is None:
        raise http_error(503, "data_disabled", "DB 설정 없음")
    return catalog


def _read(fn, *args):  # noqa: ANN001, ANN202 — 데이터 조회 하나를 HTTP 오류로 감싼다
    try:
        return fn(*args)
    except AlarmInputError as exc:
        raise http_error(exc.status, exc.code, exc.message) from exc
    except AlertNotFound as exc:
        raise http_error(404, "not_found", "알림 없음") from exc
    except AlertFilterError as exc:
        raise http_error(422, "bad_request", str(exc)) from exc
    except LoadNotAvailable as exc:
        raise http_error(503, "load_unavailable", str(exc)) from exc
    except Exception as exc:
        log.exception("알림 조회 실패")
        raise http_error(503, "data_unavailable", "알림 조회 실패") from exc


def _filter(
    type: _TYPE = None,  # noqa: A002 — 명세의 쿼리 이름
    level: Annotated[str | None, Query(max_length=20)] = None,
    facility_id: Annotated[list[str] | None, Query()] = None,
    start: date | None = None,
    end: date | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> AlarmFilter:
    return AlarmFilter(
        tuple(type or ()), level or None, tuple(facility_id or ()), start, end, q.strip() if q and q.strip() else None
    )


def _everything(catalog: DataCatalog) -> list[dict[str, Any]]:
    return alarms.items(_read(catalog.alerts, {})[1])


def _matching(catalog: DataCatalog, flt: AlarmFilter) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]] | None]:
    """(load_id, 조건에 맞는 알림, 조건 없는 전체 알림). 유형으로 거를 때만 전체를 먼저 읽어 유형을 확인한다."""
    filters = _read(flt.data_filters)
    everything = None
    if flt.types:
        everything = _everything(catalog)
        _read(alarms.check_types, flt.types, everything)
    load_id, data = _read(catalog.alerts, filters)
    return load_id, [a for a in alarms.items(data) if alarms.matches(a, flt.q)], everything


def _basis(catalog: DataCatalog, load_id: str) -> dict[str, Any]:
    latest = None
    try:
        latest = catalog.latest_dates(basis.PUBLIC_UNTIL)
    except Exception:  # 자료 기준의 지표별 날짜만 비게 된다. 알림 조회는 막지 않는다
        log.exception("자료 기준 조회 실패")
    return {"data_basis": basis.normal_basis(latest), "data_scope": basis.db_scope(load_id)}


@router.get("/summary", response_model=AlarmSummary, responses=_ERRORS,
            summary="알림 지표(알림 수·유형별·등급별·알림 많은 설비). 목록과 같은 필터를 받는다")  # fmt: skip
def alarm_summary(
    catalog: Annotated[DataCatalog | None, Depends(get_catalog)],
    flt: Annotated[AlarmFilter, Depends(_filter)],
    _user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    cat = _catalog(catalog)
    load_id, rows, _ = _matching(cat, flt)
    return {**_basis(cat, load_id), **alarms.summary(rows)}


@router.get("", response_model=AlarmList, responses=_ERRORS,
            summary="알림 목록. 기간은 발생 기간과 하루라도 겹치면 포함, 끝날 최근 순")  # fmt: skip
def alarm_list(
    catalog: Annotated[DataCatalog | None, Depends(get_catalog)],
    flt: Annotated[AlarmFilter, Depends(_filter)],
    _user: Annotated[User, Depends(get_current_user)],
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 10,
) -> dict[str, Any]:
    cat = _catalog(catalog)
    load_id, rows, everything = _matching(cat, flt)
    if everything is None:
        everything = _everything(cat) if flt != AlarmFilter() else rows
    return {**_basis(cat, load_id), "items": alarms.page(rows, page, size), "page": page, "size": size,
            "total": len(rows), "total_all": len(everything)}  # fmt: skip


@router.get("/{alarm_id}", response_model=AlarmDetail, responses={**_ERRORS, 404: {"model": ErrorBody}},
            summary="알림 상세(머리·근거·일별 대조표·비교 3종). 재점검은 1차에 없음")  # fmt: skip
def alarm_detail(
    alarm_id: Annotated[str, Path(max_length=100)],
    catalog: Annotated[DataCatalog | None, Depends(get_catalog)],
    _user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    cat = _catalog(catalog)
    bundle = _read(cat.alert_bundle, alarm_id)
    return {**_basis(cat, bundle.load_id), **alarms.detail(bundle)}
