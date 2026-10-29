"""caveat 조건 함수 — README_데이터사전 「알려진 한계」 표를 규칙 하나 = 함수 하나로 옮긴다.

근거: DEC-20261028-04 3절(승인). 입력은 판정 재료(지표 이름·요청 기간·`Usage` 값)만 받고 도구 결과 형식에 묶이지 않는다.
호출마다 어느 규칙을 언제 적용할지(값을 낸 호출에만 붙는 묶음 등)는 판정기가 정한다.

`window`는 원래 요청 기간을 공통 지원 범위로 자른 기간이다(겹치지 않으면 None → 기간 기준 규칙은 해당 없음).
아래 날짜는 데이터사전이 정한 구간이며, 실제 데이터와 맞는지는 needs_data 테스트가 확인한다.
`UNIT_CORRECTED_2025H1`은 기간이 아니라 계산에 쓴 행의 `단위보정` 열로 판정한다(주최 측 회신 2026-10-29).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from . import metrics as m
from .selection import Period

# 일사는 2024-03-07부터. 첫 관측일 2024-03-06은 부분 관측이라 이날까지 없음으로 본다(정제 규칙 5)
IRRADIANCE_MISSING_UNTIL = date(2024, 3, 6)
# 기상은 2025-12-31까지 확보. 2026년은 없음
WEATHER_MISSING_FROM = date(2026, 1, 1)
# 발전량을 쓰는 지표: 발전량, 이를 쓴 이용률·추정정산액·효율
GENERATION_FAMILY = frozenset({*m.names(m.FACILITY_METRICS), *m.names(m.EFFICIENCY_METRICS)})
SETTLEMENT = m.FACILITY_METRICS[2].name


def uses_generation(metrics: Iterable[str]) -> bool:
    return bool(GENERATION_FAMILY & set(metrics))


def unit_corrected_2025h1(metrics: Iterable[str], unit_corrected_rows: int) -> bool:
    """`UNIT_CORRECTED_2025H1`: 발전량 계열이고 **계산에 쓴 행** 중 `단위보정`이 Y(÷1000)인 행이 하나라도 있음.

    주최 측 회신(2026-10-29): 질의한 기간이 아니라 계산에 쓴 행 기준이며, 날짜 비교 대신 이 열을 직접 본다.
    값 없이 거절하면 쓴 행이 없으니 해당 없다. 발전량 0 행도 쓴 행이다(보정 구간의 0 행이면 ZERO_OR_MISSING_DAYS와 함께).
    `unit_corrected_rows`는 도구가 계산에 쓴 행만 센 값(`Usage.unit_corrected_rows`)이다.
    """
    return uses_generation(metrics) and unit_corrected_rows > 0


def no_irradiance_before_2024_03(irradiance_requested: bool, window: Period | None) -> bool:
    """`NO_IRRADIANCE_BEFORE_2024_03`: 일사를 쓰거나 요청했고 요청 기간이 2024-03-06을 포함한 그 이전을 포함."""
    return irradiance_requested and window is not None and window.start <= IRRADIANCE_MISSING_UNTIL


def no_weather_2026(weather_requested: bool, window: Period | None) -> bool:
    """`NO_WEATHER_2026`: 기상을 쓰거나 요청했고 요청 기간이 2026년과 겹침. 발전량·SMP만이면 해당 없음."""
    return weather_requested and window is not None and window.end >= WEATHER_MISSING_FROM


def estimated_settlement(metrics: Iterable[str], presented: bool) -> bool:
    """`ESTIMATED_SETTLEMENT`: 추정정산액 값을 답으로 냄."""
    return presented and SETTLEMENT in set(metrics)


def generation_zero_or_missing(metrics: Iterable[str], zero_days: int, missing_days: int) -> bool:
    """`ZERO_OR_MISSING_DAYS`의 데이터 조건: 발전량 계열을 썼고 계산에 쓴 설비·기간에 발전량 0 행이나 누락이 있음.

    기상·SMP·이용률·용량 결측은 해당 없다(그 결측은 `Usage.zero_days`·`missing_days`에 들어가지 않는다).
    값을 낸 호출에만 붙일지 등 적용 시점은 판정기 몫이다(DEC-20261028-04 보완 합의 대기).
    """
    return uses_generation(metrics) and (zero_days > 0 or missing_days > 0)
