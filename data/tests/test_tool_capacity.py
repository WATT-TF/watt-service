"""tools/capacity.py `get_capacity_factor`: 이용률 단순평균, 효율(기간 합계의 비율·날짜당 일사 한 번·그날 용량·제외 사유) (합성 + 실제 데이터)."""

from __future__ import annotations

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import registry
from watt_data.query.common import ToolResult

IRR = "일사합_MJm2"


def _call(frames, **args):
    result = registry.call("get_capacity_factor", args, frames)
    assert isinstance(result, ToolResult), result
    return result


def util_row(facility_id, day, utilization, kwh="1", capacity="100"):
    """01 한 행(이용률을 직접 지정)."""
    return f"{facility_id},이름,본부,지상형,{day},{capacity},{kwh},{utilization},N,{kwh},"


def _first(result):
    return result.values[0]


def _ranked(result):
    return [(v.facility_id, v.value, v.rank, v.observed_days) for v in result.values if v.rank is not None]


def _excluded(result):
    return sorted((e.reason, e.days) for e in result.usage.excluded_days)


# ── 이용률 ───────────────────────────────────────────────────────────────


def test_utilization_is_simple_mean_not_capacity_weighted(make_frames):
    # 설비-일 행 단순평균: (10% + 30%) / 2 = 20%. 용량 가중(100·1000)이면 약 28.2%가 된다
    frames = make_frames(
        [
            util_row("XA-PV01", "2024-05-01", "0.1", capacity="100"),
            util_row("XB-PV01", "2024-05-01", "0.3", capacity="1000"),
        ]
    )
    result = _call(frames, start_date="2024-05-01", end_date="2024-05-01")
    total = _first(result)
    assert (total.label, total.unit, total.observed_days) == ("기간 평균 이용률", "%", 1)
    assert total.value == pytest.approx(20.0)
    assert "용량 가중 없음" in total.formula
    assert _ranked(result) == [("XB-PV01", pytest.approx(30.0), 1, 1), ("XA-PV01", pytest.approx(10.0), 2, 1)]
    assert result.usage.metrics == ("이용률",) and not result.usage.weather_requested


def test_utilization_blank_is_missing_not_zero(make_frames):
    frames = make_frames([util_row("XA-PV01", "2024-05-01", "0.2"), util_row("XA-PV01", "2024-05-02", "")])
    result = _call(frames, start_date="2024-05-01", end_date="2024-05-03", facility_ids=["XA-PV01"])
    assert _first(result).value == pytest.approx(20.0)  # 빈 값을 영으로 넣으면 10%
    # 이용률만 빈 행은 발전량 결측(missing_days)이 아니라 metric_missing(설비-일 수)이다. 05-03은 데이터 기간 밖
    assert result.usage.missing_days == 0 and _excluded(result) == [("metric_missing", 1)]
    assert result.coverage == "partial"
    assert any("이용률 값이 빈" in n for n in result.notes)
    assert not any(
        "발전량 값이 비었거나" in n for n in result.notes
    )  # 발전량은 정상이므로 발전량 결측으로 안내하지 않는다
    assert result.evidence[0].columns == ("설비ID", "일자", "이용률") and result.evidence[0].row_count == 2


def test_utilization_ties_and_notes(make_frames):
    frames = make_frames([util_row("XB-PV01", "2024-06-01", "0.2"), util_row("XA-PV01", "2024-06-01", "0.2")])
    result = _call(frames, start_date="2024-06-01", end_date="2024-06-01")
    assert [fid for fid, *_ in _ranked(result)] == ["XA-PV01", "XB-PV01"]  # 동률은 설비ID 오름차순
    assert any("단순평균" in n for n in result.notes)
    assert not any(ch.isdigit() for n in result.notes for ch in n)


# ── 효율 ─────────────────────────────────────────────────────────────────


def _efficiency_frames(make_frames, weather_row, gen, irradiance):
    """gen: (설비, 일자, 발전량, 용량) 목록, irradiance: {일자: 일사(빈 문자열이면 결측)}."""
    rows = [util_row(fid, day, "0.1", kwh=kwh, capacity=cap) for fid, day, kwh, cap in gen]
    weather = [weather_row(day, {IRR: value}) for day, value in irradiance.items()]
    return make_frames(rows, weather_rows=weather)


def test_period_efficiency_is_ratio_of_sums_not_mean_of_ratios(make_frames, weather_row):
    # 1일 10/5 = 2.0, 2일 30/30 = 1.0 → 날짜 비율 평균은 1.5지만 기간 값은 40/35
    frames = _efficiency_frames(
        make_frames,
        weather_row,
        [("XA-PV01", "2024-07-01", "10", "100"), ("XA-PV01", "2024-07-02", "30", "100")],
        {"2024-07-01": "5", "2024-07-02": "30"},
    )
    result = _call(
        frames, start_date="2024-07-01", end_date="2024-07-02", facility_ids=["XA-PV01"], metric="kwh_per_mj"
    )
    total = _first(result)
    assert (total.label, total.unit, total.observed_days) == ("기간 kwh_per_mj", "kWh/MJ", 2)
    assert total.value == pytest.approx(40 / 35)
    # 효율 정의는 팀이 정하므로 더한 행과 뺀 날의 기준까지 formula에 적는다(데이터사전: 다른 방식은 formula에 명시)
    assert total.formula == (
        "Σ발전량_kWh ÷ Σ일사합_MJm2, 분자는 그날 01 행이 있는 설비만 더함(빈 발전량은 0), 일사는 날짜당 한 번, "
        "제외: 일사 결측·0인 날, 대상 설비 행이 하나도 없는 날"
    )
    assert result.coverage == "full" and result.usage.excluded_days == ()


def test_group_counts_irradiance_once_per_date(make_frames, weather_row):
    # 같은 날 두 설비 10 + 20, 일사 10 → 30/10 = 3.0 (일사를 설비마다 더한 30/20이 아니다)
    frames = _efficiency_frames(
        make_frames,
        weather_row,
        [("XA-PV01", "2024-07-01", "10", "100"), ("XB-PV01", "2024-07-01", "20", "100")],
        {"2024-07-01": "10"},
    )
    result = _call(frames, start_date="2024-07-01", end_date="2024-07-01", metric="kwh_per_mj")
    assert _first(result).value == pytest.approx(3.0)
    assert _ranked(result) == [("XB-PV01", pytest.approx(2.0), 1, 1), ("XA-PV01", pytest.approx(1.0), 2, 1)]
    assert any("날짜별 발전량 합" in n for n in result.notes)


def test_per_capacity_uses_that_days_capacity(make_frames, weather_row):
    # 용량이 100 → 200으로 바뀐다. Σ발전량 200 ÷ Σ(용량 × 일사) (100×1 + 200×1) = 2/3
    frames = _efficiency_frames(
        make_frames,
        weather_row,
        [("XA-PV01", "2026-03-31", "100", "100"), ("XA-PV01", "2026-04-01", "100", "200")],
        {"2026-03-31": "1", "2026-04-01": "1"},
    )
    result = _call(
        frames, start_date="2026-03-31", end_date="2026-04-01", facility_ids=["XA-PV01"], metric="kwh_per_kw_mj"
    )
    assert _first(result).value == pytest.approx(200 / 300) and _first(result).unit == "kWh/kW/MJ"
    assert result.evidence[0].columns == ("설비ID", "일자", "발전량_kWh", "설비용량_kW")


def test_excluded_days_by_reason_and_zero_generation_is_kept(make_frames, weather_row):
    frames = _efficiency_frames(
        make_frames,
        weather_row,
        [
            ("XA-PV01", "2024-08-01", "10", "100"),  # 유효
            ("XA-PV01", "2024-08-02", "0", "100"),  # 발전량 영: 값이므로 넣는다
            ("XA-PV01", "2024-08-03", "10", "100"),  # 일사 빈 값
            ("XA-PV01", "2024-08-04", "10", "100"),  # 일사 영
            ("XA-PV01", "2024-08-05", "10", "100"),  # 02 행 없음
            ("XB-PV01", "2024-08-01", "10", "100"),
            ("XB-PV01", "2024-08-02", "10", "100"),
            ("XB-PV01", "2024-08-03", "10", "100"),
            ("XB-PV01", "2024-08-04", "10", "100"),
            ("XB-PV01", "2024-08-05", "10", "100"),
            ("XB-PV01", "2024-08-07", "10", "100"),  # 08-06: XA·XB 모두 데이터 기간 안인데 XB 행 없음 → XA만 더한다
            ("XA-PV01", "2024-08-06", "10", "100"),
            ("XA-PV01", "2024-08-07", "10", "100"),
        ],
        {
            "2024-08-01": "10",
            "2024-08-02": "10",
            "2024-08-03": "",
            "2024-08-04": "0",
            "2024-08-06": "10",
            "2024-08-07": "10",
        },
    )
    result = _call(frames, start_date="2024-08-01", end_date="2024-08-07", metric="kwh_per_mj")
    assert _excluded(result) == [("irradiance_missing", 2), ("irradiance_zero", 1)]
    total = _first(result)
    assert total.observed_days == 4  # 08-01, 08-02, 08-06(XA만), 08-07
    # 발전량 영인 날의 분자 0과 분모 일사가 함께 들어가고, XB 행이 없는 08-06은 XA 10만 더한다(회신 ①)
    assert total.value == pytest.approx((20 + 10 + 10 + 20) / 40)
    assert any("행이 있는 설비만 더해" in n for n in result.notes)
    assert result.coverage == "partial" and any("함께 뺐다" in n for n in result.notes)
    assert not any("용량" in n for n in result.notes)  # kwh_per_mj는 용량을 쓰지 않으므로 안내에도 넣지 않는다


def test_facility_outside_its_data_period_does_not_drop_the_day(make_frames, weather_row):
    # XB는 09-02부터 데이터가 있다. 09-01은 XA만으로 유효한 날이다
    frames = _efficiency_frames(
        make_frames,
        weather_row,
        [
            ("XA-PV01", "2024-09-01", "10", "100"),
            ("XA-PV01", "2024-09-02", "10", "100"),
            ("XB-PV01", "2024-09-02", "30", "100"),
        ],
        {"2024-09-01": "10", "2024-09-02": "10"},
    )
    result = _call(frames, start_date="2024-09-01", end_date="2024-09-02", metric="kwh_per_mj")
    assert result.usage.excluded_days == () and _first(result).observed_days == 2
    assert _first(result).value == pytest.approx((10 + 40) / 20)
    assert [(fid, days) for fid, _, _, days in _ranked(result)] == [("XB-PV01", 1), ("XA-PV01", 2)]


def test_capacity_is_required_only_for_per_capacity_metric(make_frames, weather_row):
    # 용량이 빈 행: kwh_per_mj는 발전량·일사만 쓰므로 계산된다(10 ÷ 5). kwh_per_kw_mj는 그날을 capacity_missing으로 뺀다
    rows = ["XA-PV01,이름,본부,지상형,2024-07-01,,10,0.1,N,10,"]
    frames = make_frames(rows, weather_rows=[weather_row("2024-07-01", {IRR: "5"})])
    args = {"start_date": "2024-07-01", "end_date": "2024-07-01", "facility_ids": ["XA-PV01"]}
    plain = _call(frames, **args, metric="kwh_per_mj")
    assert _first(plain).value == pytest.approx(2.0) and plain.coverage == "full" and plain.usage.excluded_days == ()
    scaled = _call(frames, **args, metric="kwh_per_kw_mj")
    assert scaled.coverage == "none" and scaled.values == ()
    assert _excluded(scaled) == [("capacity_missing", 1)]  # 발전량 결측(generation_missing)과 구분한다
    assert any("설비용량이 빠진" in n for n in scaled.notes)
    assert not any(ch.isdigit() for n in scaled.notes for ch in n)


def test_no_valid_day_returns_none_not_zero(make_frames, weather_row):
    frames = _efficiency_frames(make_frames, weather_row, [("XA-PV01", "2026-01-01", "10", "100")], {})
    result = _call(
        frames, start_date="2026-01-01", end_date="2026-01-01", facility_ids=["XA-PV01"], metric="kwh_per_mj"
    )
    assert result.coverage == "none" and result.values == ()
    assert _excluded(result) == [("irradiance_missing", 1)]


def test_efficiency_usage_evidence_and_notes(make_frames, weather_row):
    frames = _efficiency_frames(
        make_frames,
        weather_row,
        [("XA-PV01", "2023-11-01", "10", "100"), ("XA-PV01", "2023-11-02", "10", "100")],
        {"2023-11-01": "10"},
    )
    result = _call(
        frames, start_date="2023-10-01", end_date="2023-11-02", facility_ids=["XA-PV01"], metric="kwh_per_mj"
    )
    assert (result.usage.weather_requested, result.usage.irradiance_requested, result.usage.clipped) == (
        True,
        True,
        True,
    )
    gen, weather = result.evidence
    assert gen.columns == ("설비ID", "일자", "발전량_kWh") and gen.row_count == 2
    assert (weather.source_file, weather.columns, weather.row_count) == ("02_보령ASOS_일별집계.csv", ("일자", IRR), 1)
    assert result.coverage == "partial"
    assert not any(ch.isdigit() for n in result.notes for ch in n)


# ── 실제 데이터 ─────────────────────────────────────────────────────────


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
@pytest.mark.parametrize(
    ("start", "end", "facilities"),
    [
        ("2023-11-01", "2026-08-31", None),
        ("2025-01-01", "2025-06-30", ["BR-PV03", "SB-PV02"]),
        ("2026-04-01", "2026-08-31", ["BR-PV06"]),
    ],
)
def test_utilization_matches_existing_function(start, end, facilities):
    from watt_data.query.calculations import average_utilization
    from watt_data.query.frames import load_frames

    frames = load_frames()
    args = {"start_date": start, "end_date": end, **({"facility_ids": facilities} if facilities else {})}
    result = _call(frames, **args)
    expected = average_utilization(list(frames.generation), start, end, list(result.members.included)).value
    assert _first(result).value == pytest.approx(expected * 100, rel=1e-12)


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
@pytest.mark.parametrize("metric", ["kwh_per_mj", "kwh_per_kw_mj"])
def test_single_facility_efficiency_matches_04(metric):
    """한 설비의 효율 값이 04(발전량·용량·일사가 한 행에 있음)로 따로 계산한 값과 같다."""
    from watt_data.query.frames import load_frames

    frames = load_frames()
    start, end = "2024-04-01", "2025-12-31"
    rows = [r for r in frames.integrated if r["설비ID"] == "BR-PV03" and start <= r["일자"] <= end]
    valid = [r for r in rows if r[IRR].strip() and float(r[IRR]) > 0]
    numerator = sum(float(r["발전량_kWh"]) for r in valid)
    denominator = sum(float(r[IRR]) * (float(r["설비용량_kW"]) if metric == "kwh_per_kw_mj" else 1) for r in valid)
    result = _call(frames, start_date=start, end_date=end, facility_ids=["BR-PV03"], metric=metric)
    assert _first(result).value == pytest.approx(numerator / denominator, rel=1e-12)
    assert _first(result).observed_days == len(valid)
