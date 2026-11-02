"""query/contribution.py: 기여 분석(비교 값 4개·비 3개·로그 분해 몫 2개, DEC-20261031-01 결정 4~7, 합성 입력)."""

from __future__ import annotations

import math

import pytest

from watt_data.query import registry
from watt_data.query.common import ToolResult
from watt_data.query.contribution import contribution

SMP = "SMP_주간평균_07to18"
BOTH = ["XA-PV01", "XB-PV01"]
WINDOW = {"start_date": "2024-07-01", "end_date": "2024-09-30"}
# 달마다 하루(기간 양끝 07-01·09-30 포함, 설비 데이터 기간이 계산 기간을 덮는다). 값 = (설비당 kWh, SMP)
BASE = {"2024-07-01": ("10", "100"), "2024-08-15": ("30", "150"), "2024-09-30": ("20", "100")}


@pytest.fixture
def build(make_frames, gen_row, smp_row):
    def frames(days=BASE, facilities=BOTH, extra=(), capacity=None):
        rows = [gen_row(f, d, kwh) for f in facilities for d, (kwh, _) in days.items()]
        rows += [gen_row(*row) for row in extra]
        if capacity:  # (설비, 일자, 용량): 그날 행의 용량을 바꾼다
            facility, day, kw = capacity
            rows = [r for r in rows if not r.startswith(f"{facility},이름,본부,지상형,{day},")]
            rows.append(gen_row(facility, day, days[day][0], capacity=kw))
        smp = [smp_row(d, {SMP: price}) for d, (_, price) in days.items() if price]
        return make_frames(rows, smp_rows=smp)

    return frames


def _series(frames, metric, facility_ids=BOTH, window=WINDOW) -> ToolResult:
    args = {"metric": metric, **window}
    if metric != "SMP":
        args["facility_ids"] = facility_ids
    result = registry.call("get_monthly_series", args, frames)
    assert isinstance(result, ToolResult), result
    return result


def _run(frames, facility_ids=BOTH, window=WINDOW):
    parts = [_series(frames, metric, facility_ids, window) for metric in ("추정정산액", "발전량", "SMP")]
    return contribution(*parts, frames)


def _values(result):
    return {row.label: row.value for row in result.values}


def test_ratios_and_log_shares_on_the_top_settlement_month(build):
    # 정산액 7월 2,000·8월 9,000·9월 4,000 → 최고 8월, 월평균 5,000 → 정산액 비 1.8
    # 발전량 20·60·40 → 월평균 40 → 1.5. 가중 SMP 8월 9,000/60 = 150, 기간 15,000/120 = 125 → 1.2
    result = _run(build())
    assert (result.month, result.reason, result.capacity_changed) == ("2024-08", None, False)
    values = _values(result)
    assert values == {
        "추정정산액 월평균(3개월)": pytest.approx(5000.0),
        "발전량 월평균(3개월)": pytest.approx(40.0),
        "발전량 가중 SMP(2024-08)": pytest.approx(150.0),
        "발전량 가중 SMP(기간)": pytest.approx(125.0),
        "정산액 비(2024-08 ÷ 월평균)": pytest.approx(1.8),
        "발전량 비(2024-08 ÷ 월평균)": pytest.approx(1.5),
        "발전량 가중 SMP 비(2024-08 ÷ 기간)": pytest.approx(1.2),
        "발전량 몫(2024-08)": pytest.approx(math.log(1.5) / math.log(1.8) * 100),
        "SMP 몫(2024-08)": pytest.approx(math.log(1.2) / math.log(1.8) * 100),
    }
    s_mean, g_mean, p_month, p_total, settle, gen, price, gen_share, smp_share = (row.value for row in result.values)
    assert settle == pytest.approx(gen * price)  # 정의상 성립
    # 비는 함께 낸 값으로 다시 나온다
    assert (gen, price) == (pytest.approx(60 / g_mean), pytest.approx(p_month / p_total))
    assert gen_share + smp_share == pytest.approx(100.0)
    assert [row.unit for row in result.values] == ["원", "kWh", "원/kWh", "원/kWh", "배", "배", "배", "%", "%"]


def test_rows_have_no_facility_or_period_and_point_at_the_settlement_evidence(build):
    frames = build()
    settlement = _series(frames, "추정정산액")
    result = contribution(settlement, _series(frames, "발전량"), _series(frames, "SMP"), frames)
    top = next(row for row in settlement.values if row.label == "최고 월")
    assert all((r.facility_id, r.period_start, r.period_end, r.rank) == (None, None, None, None) for r in result.values)
    assert {r.evidence for r in result.values} == {top.evidence}
    assert all("월평균" in r.formula for r in result.values if r.unit == "%")


def test_a_ratio_below_one_gives_a_negative_share(build):
    # 7월 발전량 20(월평균 40의 0.5배)인데 SMP 300이라 정산액 최고 달 → 발전량 몫 음수, SMP 몫 100 초과
    days = {"2024-07-01": ("10", "300"), "2024-08-15": ("30", "50"), "2024-09-30": ("20", "100")}
    result = _run(build(days))
    gen_share, smp_share = (row.value for row in result.values[7:])
    assert result.month == "2024-07" and result.reason is None
    assert gen_share < 0 < 100 < smp_share
    assert gen_share + smp_share == pytest.approx(100.0)


@pytest.mark.parametrize(
    ("days", "window"),
    [
        # 모든 달 정산액이 같다(2,000)
        ({d: ("10", "100") for d in BASE}, WINDOW),
        # 한 달뿐이다
        (
            {"2024-07-01": ("10", "100"), "2024-07-31": ("20", "100")},
            {"start_date": "2024-07-01", "end_date": "2024-07-31"},
        ),
    ],
)
def test_no_change_gives_ratios_only(build, days, window):
    result = _run(build(days), window=window)
    assert result.reason == "no_change"
    assert [row.unit for row in result.values] == ["원", "kWh", "원/kWh", "원/kWh", "배", "배", "배"]
    assert all(row.value == pytest.approx(1.0) for row in result.values[4:])


def test_facility_joining_mid_period_is_not_derivable(build):
    # XA-PV02는 08-15부터 데이터가 있다 → 실제 계산 기간이 요청보다 짧다(compare.derivable)
    frames = build(extra=[("XA-PV02", "2024-08-15", "30"), ("XA-PV02", "2024-09-30", "20")])
    result = _run(frames, facility_ids=["XA-PV01", "XA-PV02"])
    assert (result.month, result.values, result.reason) == (None, (), "not_derivable")


def test_month_sets_that_differ_are_not_computed(build):
    # 8월 SMP가 없다 → 정산액·SMP에는 8월 행이 없고 발전량에는 있다
    days = {**BASE, "2024-08-15": ("30", "")}
    result = _run(build(days))
    assert (result.values, result.reason) == ((), "months_differ")


def test_zero_values_cannot_be_divided(build):
    days = {d: ("0", "100") for d in BASE}
    result = _run(build(days))
    assert (result.values, result.reason) == ((), "invalid_value")


def test_capacity_change_is_reported_without_blocking_the_shares(build):
    # XA-PV01 9월 용량 100 → 120. 몫은 그대로 내고(결정 7), 요약 주의 문장 재료만 켠다
    result = _run(build(capacity=("XA-PV01", "2024-09-30", "120")))
    assert result.capacity_changed is True
    assert result.reason is None and len(result.values) == 9


def test_inputs_must_be_the_three_series_over_the_same_period_and_facilities(build):
    frames = build()
    settlement, generation, smp = (_series(frames, metric) for metric in ("추정정산액", "발전량", "SMP"))
    with pytest.raises(ValueError, match="결과가 아니다"):
        contribution(generation, settlement, smp, frames)
    other = _series(frames, "SMP", window={"start_date": "2024-07-01", "end_date": "2024-08-31"})
    with pytest.raises(ValueError, match="계산 기간"):
        contribution(settlement, generation, other, frames)
    one = _series(frames, "발전량", facility_ids=["XA-PV01"])
    with pytest.raises(ValueError, match="설비"):
        contribution(settlement, one, smp, frames)
