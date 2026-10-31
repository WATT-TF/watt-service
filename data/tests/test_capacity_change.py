"""query/capacity_change.py: 계산 기간 안 등록 용량 변경 감지(DEC-20261031-01 결정 7, 합성 입력)."""

from __future__ import annotations

import pytest

from watt_data.query import registry
from watt_data.query.capacity_change import capacity_changed
from watt_data.query.common import ToolResult

SMP = "SMP_주간평균_07to18"


@pytest.fixture
def frames(make_frames, gen_row, smp_row):
    """XA-PV01 용량 100 → 2024-07-03부터 99.95(아주 작은 변경). XB-PV01 100 그대로. XA-PV02는 07-02부터 합류(용량 50 그대로).
    XB-PV01 07-04 용량 빈 값."""
    rows = [
        gen_row("XA-PV01", "2024-07-01", "10"),
        gen_row("XA-PV01", "2024-07-02", "10"),
        gen_row("XA-PV01", "2024-07-03", "10", capacity="99.95"),
        gen_row("XA-PV01", "2024-07-04", "10", capacity="99.95"),
        gen_row("XB-PV01", "2024-07-01", "10"),
        gen_row("XB-PV01", "2024-07-02", "10"),
        gen_row("XB-PV01", "2024-07-03", "10"),
        gen_row("XB-PV01", "2024-07-04", "10", capacity=""),
        gen_row("XA-PV02", "2024-07-02", "5", capacity="50"),
        gen_row("XA-PV02", "2024-07-03", "5", capacity="50"),
        gen_row("XA-PV02", "2024-07-04", "5", capacity="50"),
    ]
    days = ("2024-07-01", "2024-07-02", "2024-07-03", "2024-07-04")
    return make_frames(rows, smp_rows=[smp_row(d, {SMP: "100"}) for d in days])


def _call(frames, tool, start, end, **args) -> ToolResult:
    result = registry.call(tool, {"start_date": start, "end_date": end, **args}, frames)
    assert isinstance(result, ToolResult), result
    return result


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("2024-07-02", "2024-07-03", True),  # 변경 전날 ~ 변경일
        ("2024-07-01", "2024-07-04", True),
        ("2024-07-03", "2024-07-04", False),  # 변경일부터 시작
        ("2024-07-01", "2024-07-02", False),  # 변경 전에 끝남
    ],
)
def test_change_inside_the_calculated_period_only(frames, start, end, expected):
    result = _call(frames, "get_generation", start, end, facility_ids=["XA-PV01"])
    assert capacity_changed(result, frames) is expected


def test_any_included_facility_counts_and_there_is_no_threshold(frames):
    # 100 → 99.95 kW(0.05%)도 바뀐 것이다. 다른 설비가 그대로여도 하나라도 바뀌면 참
    result = _call(frames, "get_monthly_series", "2024-07-01", "2024-07-04", metric="발전량")
    assert set(result.members.included) == {"XA-PV01", "XA-PV02", "XB-PV01"}
    assert capacity_changed(result, frames) is True


def test_joining_mid_period_and_blank_capacity_are_not_changes(frames):
    # XA-PV02는 07-02부터 데이터가 있지만 용량은 처음부터 같다(합류는 derivable이 본다). XB-PV01 빈 용량 값은 세지 않는다
    for facility in ("XA-PV02", "XB-PV01"):
        result = _call(frames, "get_generation", "2024-07-01", "2024-07-04", facility_ids=[facility])
        assert capacity_changed(result, frames) is False, facility


def test_tools_without_facilities_are_never_changed(frames):
    result = _call(frames, "get_smp", "2024-07-01", "2024-07-04", kind="주간평균")
    assert result.members is None
    assert capacity_changed(result, frames) is False
