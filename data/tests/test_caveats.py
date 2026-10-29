"""query.caveats: 데이터사전 「알려진 한계」 조건 함수(경계일), 실제 데이터와 구간 일치 (합성 + 실제 데이터)."""

from __future__ import annotations

from datetime import date

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import caveats as c
from watt_data.query import metrics as m
from watt_data.query.selection import Period

D = date.fromisoformat
GEN, UTIL, SETTLE = m.names(m.FACILITY_METRICS)
EFF = m.names(m.EFFICIENCY_METRICS)
RAIN, SMP = "강수량", m.SMP_METRIC.name


def P(start, end):
    return Period(D(start), D(end))


@pytest.mark.parametrize(
    ("metrics", "rows", "expected"),
    [
        ((GEN,), 1, True),  # 계산에 쓴 보정 행이 있음
        ((GEN,), 0, False),  # 기간이 보정 구간과 겹쳐도 쓴 보정 행이 없으면 해당 없음
        ((UTIL,), 3, True),
        ((SETTLE,), 2, True),
        ((EFF[0],), 1, True),
        ((RAIN,), 5, False),  # 기상만
        ((SMP,), 5, False),  # SMP만
    ],
)
def test_unit_corrected_is_based_on_rows_used(metrics, rows, expected):
    """주최 측 회신(2026-10-29): 질의 기간이 아니라 계산에 쓴 행의 단위보정 열 기준."""
    assert c.unit_corrected_2025h1(metrics, rows) is expected


@pytest.mark.parametrize(
    ("requested", "window", "expected"),
    [
        (True, P("2024-03-06", "2024-04-30"), True),  # 부분 관측일 포함
        (True, P("2024-03-07", "2024-04-30"), False),  # 첫 완전 관측일부터
        (True, P("2023-11-01", "2024-12-31"), True),
        (False, P("2023-11-01", "2024-12-31"), False),  # 일사를 안 씀
        (True, None, False),
    ],
)
def test_no_irradiance_boundary(requested, window, expected):
    assert c.no_irradiance_before_2024_03(requested, window) is expected


@pytest.mark.parametrize(
    ("requested", "window", "expected"),
    [
        (True, P("2025-12-01", "2025-12-31"), False),
        (True, P("2025-12-31", "2026-01-01"), True),
        (True, P("2026-08-01", "2026-08-31"), True),
        (False, P("2026-08-01", "2026-08-31"), False),  # 발전량·SMP만
        (True, None, False),
    ],
)
def test_no_weather_2026_boundary(requested, window, expected):
    assert c.no_weather_2026(requested, window) is expected


def test_estimated_settlement_only_when_presented():
    assert c.estimated_settlement((SETTLE,), presented=True)
    assert not c.estimated_settlement((SETTLE,), presented=False)
    assert not c.estimated_settlement((GEN,), presented=True)


def test_zero_or_missing_is_generation_data_only():
    assert c.generation_zero_or_missing((GEN,), zero_days=1, missing_days=0)
    assert c.generation_zero_or_missing((UTIL,), zero_days=0, missing_days=2)  # 이용률 계산에 쓴 발전량 행의 누락
    assert not c.generation_zero_or_missing((GEN,), zero_days=0, missing_days=0)
    assert not c.generation_zero_or_missing((RAIN,), zero_days=3, missing_days=3)  # 기상 결측은 해당 없음
    assert not c.generation_zero_or_missing((SMP,), zero_days=0, missing_days=1)


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_rule_dates_match_provided_data():
    """규칙 날짜가 실제 데이터와 같다: 일사 첫 관측일, 기상 마지막 날."""
    from watt_data.query.availability import metric_span
    from watt_data.query.frames import load_frames
    from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START

    frames = load_frames()
    window = Period(SUPPORTED_START, SUPPORTED_END)
    irradiance = metric_span(frames, m.METRICS["일사량"], window)
    assert irradiance[0] == date(2024, 3, 7) and c.IRRADIANCE_MISSING_UNTIL == date(2024, 3, 6)
    for metric in m.WEATHER_OUTPUT_METRICS:
        assert metric_span(frames, metric, window)[1] < c.WEATHER_MISSING_FROM, metric.name
