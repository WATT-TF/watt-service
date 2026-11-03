"""기여 분석·용량 변경 감지(DEC-20261031-01) — 제공 원본으로 실행.

- 용량: 01에서 등록 용량이 바뀌는 날은 2026-04-01 하루이고, 바뀌는 설비는 5기다(00 마스터 변경이력·README_데이터사전 34행).
- 기여: 도구 월 값 대신 01·03 원본 행에서 정산액(일별 발전량 × 같은 날 주간평균 SMP)과 발전량을 따로 더해 비 3개를 다시 계산한다.
"""

from __future__ import annotations

import math
from collections import defaultdict

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import registry
from watt_data.query.capacity_change import capacity_changed
from watt_data.query.common import ToolResult
from watt_data.query.contribution import contribution

pytestmark = [
    pytest.mark.needs_data,
    pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)"),
]

CHANGED = ("BR-PV03", "BR-PV04", "BR-PV05", "SB-PV01", "SB-PV02")
UNCHANGED = ("BR-PV01", "BR-PV06", "BR-PV07")
BORYEONG4 = ["BR-PV01", "BR-PV03", "BR-PV04", "BR-PV05"]


@pytest.fixture(scope="module")
def frames():
    from watt_data.query.frames import load_frames

    return load_frames()


def _call(frames, tool, args) -> ToolResult:
    result = registry.call(tool, args, frames)
    assert isinstance(result, ToolResult), result
    return result


def _series(frames, metric, start, end, facility_ids):
    args = {"metric": metric, "start_date": start, "end_date": end}
    if metric != "SMP" and facility_ids is not None:
        args["facility_ids"] = facility_ids
    return _call(frames, "get_monthly_series", args)


def _contribution(frames, start, end, facility_ids):
    parts = [_series(frames, metric, start, end, facility_ids) for metric in ("추정정산액", "발전량", "SMP")]
    return parts[0], contribution(*parts, frames)


@pytest.mark.parametrize(
    ("start", "end", "changed"),
    [
        ("2026-03-31", "2026-04-01", CHANGED),
        ("2026-04-01", "2026-08-31", ()),
        ("2023-11-01", "2026-03-31", ()),
    ],
)
def test_capacity_changes_only_on_2026_04_01_for_five_facilities(frames, start, end, changed):
    for facility in (*CHANGED, *UNCHANGED):
        result = _call(frames, "get_generation", {"start_date": start, "end_date": end, "facility_ids": [facility]})
        assert capacity_changed(result, frames) is (facility in changed), facility


@pytest.mark.parametrize(
    ("start", "end", "facility_ids", "capacity"),
    [
        ("2025-01-01", "2025-12-31", None, False),  # 8기 생략 → BR-PV06·07은 기간 전체에 데이터가 없어 양쪽 다 빠짐
        ("2024-07-01", "2025-06-30", ["보령발전본부"], False),
        ("2026-01-01", "2026-08-31", BORYEONG4, True),  # 용량만 바뀜(BR-PV04 등) → 몫은 내고 주의 재료만 켬
    ],
)
def test_ratios_match_an_independent_sum_of_raw_rows(frames, start, end, facility_ids, capacity):
    settlement, result = _contribution(frames, start, end, facility_ids)
    assert result.reason is None and result.capacity_changed is capacity
    settled, generated = _raw_monthly(frames, settlement.members.included, start, end)
    month, count = result.month, len(settled)
    s_total, g_total = sum(settled.values()), sum(generated.values())
    inputs = (s_total / count, g_total / count, settled[month] / generated[month], s_total / g_total)
    expected = (
        settled[month] / (s_total / count),
        generated[month] / (g_total / count),
        (settled[month] / generated[month]) / (s_total / g_total),
    )
    *used, settle, gen, price, gen_share, smp_share = (row.value for row in result.values)
    assert tuple(used) == pytest.approx(inputs, rel=1e-12)
    assert (settle, gen, price) == pytest.approx(expected, rel=1e-12)
    assert month == max(sorted(settled), key=lambda key: settled[key])  # 같은 값이면 이른 달
    assert gen_share == pytest.approx(math.log(gen) / math.log(settle) * 100)
    assert gen_share + smp_share == pytest.approx(100.0)


def test_facilities_joining_mid_period_block_the_analysis(frames):
    # 8기 2026-01~08: BR-PV06·07이 04-01부터 → compare.derivable 거짓
    _, result = _contribution(frames, "2026-01-01", "2026-08-31", None)
    assert (result.values, result.reason) == ((), "not_derivable")


def _raw_monthly(frames, facility_ids, start, end):
    price = {r["일자"]: float(r["SMP_주간평균_07to18"]) for r in frames.smp if r["SMP_주간평균_07to18"].strip()}
    settled, generated = defaultdict(float), defaultdict(float)
    for row in frames.generation:
        day, kwh = row["일자"], row["발전량_kWh"].strip()
        if row["설비ID"] in facility_ids and start <= day <= end and kwh:
            generated[day[:7]] += float(kwh)
            settled[day[:7]] += float(kwh) * price[day]
    return dict(settled), dict(generated)
