"""tools/settlement.py `get_settlement`: 일별 곱의 합·SMP 결측 제외·근거·ToolResult 계약 (합성 데이터 + 기존 함수·04 대조)."""

from __future__ import annotations

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import registry
from watt_data.query.common import ToolResult


def _call(frames, **args):
    result = registry.call("get_settlement", args, frames)
    assert isinstance(result, ToolResult), result
    return result


def _total(result):
    return next(v for v in result.values if v.label == "기간 합계")


def test_sum_of_daily_products_not_monthly_product(make_frames, gen_row):
    # 일별 곱의 합: 10×100 + 30×200 = 7,000. 월 발전량 × 월 평균 SMP(40 × 150 = 6,000)가 아니다
    frames = make_frames(
        [gen_row("XA-PV01", "2024-03-01", "10"), gen_row("XA-PV01", "2024-03-02", "30")],
        ["2024-03-01,100", "2024-03-02,200"],
    )
    result = _call(frames, start_date="2024-03-01", end_date="2024-03-02", facility_ids=["XA-PV01"])
    total = _total(result)
    assert (total.value, total.unit, total.observed_days) == (7000.0, "원", 2)
    assert total.formula == "sum(발전량_kWh × SMP_주간평균_07to18) on 같은 일자"
    assert result.coverage == "full" and result.usage.excluded_days == ()
    assert result.usage.metrics == ("추정정산액",)
    assert any("근사치" in n for n in result.notes)  # 항상 추정임을 알린다


def test_facility_ranking(make_frames, gen_row):
    frames = make_frames(
        [
            gen_row("XA-PV01", "2024-04-01", "1"),
            gen_row("XA-PV02", "2024-04-01", "3"),
            gen_row("XB-PV01", "2024-04-01", "3"),
        ],
        ["2024-04-01,50"],
    )
    result = _call(frames, start_date="2024-04-01", end_date="2024-04-01")
    ranked = [(v.facility_id, v.value, v.rank) for v in result.values if v.rank is not None]
    assert ranked == [("XA-PV02", 150.0, 1), ("XB-PV01", 150.0, 2), ("XA-PV01", 50.0, 3)]
    assert _total(result).value == 350.0


def test_day_without_smp_is_excluded_not_zero(make_frames, gen_row):
    frames = make_frames(
        [
            gen_row("XA-PV01", "2024-05-01", "10"),
            gen_row("XA-PV01", "2024-05-02", "20"),  # SMP 값이 빔
            gen_row("XA-PV01", "2024-05-03", "30"),  # SMP 행이 없음
        ],
        ["2024-05-01,100", "2024-05-02,"],
    )
    result = _call(frames, start_date="2024-05-01", end_date="2024-05-03", facility_ids=["XA-PV01"])
    assert _total(result).value == 1000.0 and _total(result).observed_days == 1
    assert [(e.reason, e.days) for e in result.usage.excluded_days] == [("smp_missing", 2)]
    assert result.coverage == "partial"
    assert any("채우지 않고 계산에서 뺐다" in n for n in result.notes)
    assert result.to_dict()["usage"]["excluded_days"] == [{"reason": "smp_missing", "days": 2}]


def test_no_smp_at_all_is_none(make_frames, gen_row):
    frames = make_frames([gen_row("XA-PV01", "2024-06-01", "10")], [])
    result = _call(frames, start_date="2024-06-01", end_date="2024-06-01", facility_ids=["XA-PV01"])
    assert result.coverage == "none" and result.values == ()
    assert result.usage.excluded_days[0].days == 1


def test_generation_zero_blank_and_absent_rows(make_frames, gen_row):
    frames = make_frames(
        [
            gen_row("XA-PV01", "2024-07-01", "4"),
            gen_row("XA-PV01", "2024-07-02", "0"),  # 0 행: 0원으로 포함
            gen_row("XA-PV01", "2024-07-03", ""),  # 빈 값: 0으로 바꾸지 않음
            # 07-04 행 없음
            gen_row("XA-PV01", "2024-07-05", "1"),
        ],
        [f"2024-07-0{d},10" for d in range(1, 6)],
    )
    result = _call(frames, start_date="2024-07-01", end_date="2024-07-05", facility_ids=["XA-PV01"])
    assert _total(result).value == 50.0 and _total(result).observed_days == 3
    assert (result.usage.zero_days, result.usage.missing_days) == (1, 2)
    assert result.usage.excluded_days == ()  # SMP는 모두 있음. 발전량 결측은 SMP 제외와 따로 센다


def test_unit_corrected_rows_use_corrected_kwh(make_frames, gen_row):
    frames = make_frames(
        [gen_row("XA-PV01", "2025-01-01", "2", flag="Y(÷1000)")],  # 원본 2000
        ["2025-01-01,100"],
    )
    result = _call(frames, start_date="2025-01-01", end_date="2025-01-01", facility_ids=["XA-PV01"])
    assert _total(result).value == 200.0 and result.usage.unit_corrected_rows == 1


def test_evidence_lists_both_sources(make_frames, gen_row):
    frames = make_frames(
        [gen_row("XA-PV01", "2024-08-01", "1"), gen_row("XA-PV01", "2024-08-02", "1")],
        ["2024-07-31,1", "2024-08-01,2", "2024-08-02,3", "2024-08-03,4"],
    )
    result = _call(frames, start_date="2024-08-01", end_date="2024-08-02", facility_ids=["XA-PV01"])
    gen, smp = result.evidence
    assert (gen.source_file, gen.columns, gen.row_count) == (
        "01_보령태양광_발전량_일별.csv",
        ("설비ID", "일자", "발전량_kWh"),
        2,
    )
    assert gen.filter == "설비ID in [XA-PV01] and 2024-08-01<=일자<=2024-08-02"
    assert (smp.source_file, smp.columns, smp.row_count) == (
        "03_SMP_육지_일별집계_시간별포함.csv",
        ("일자", "SMP_주간평균_07to18"),
        2,
    )
    assert smp.filter == "2024-08-01<=일자<=2024-08-02"


def test_members_and_clipped_period(make_frames, gen_row):
    frames = make_frames(
        [gen_row("XA-PV01", "2023-11-01", "2"), gen_row("XA-PV02", "2024-01-01", "5")],
        ["2023-11-01,10", "2024-01-01,10"],
    )
    result = _call(frames, start_date="2023-10-01", end_date="2023-11-01", facility_ids=["가본부"])
    assert result.usage.clipped and result.coverage == "partial"
    assert result.members.included == ("XA-PV01",)
    assert [e.facility_id for e in result.members.excluded] == ["XA-PV02"]
    assert _total(result).value == 20.0


def test_period_outside_range_is_none(make_frames, gen_row):
    frames = make_frames([gen_row("XA-PV01", "2024-01-01", "1")], ["2024-01-01,1"])
    result = _call(frames, start_date="2027-01", end_date="2027-01", facility_ids=["XA-PV01"])
    assert result.coverage == "none" and result.values == ()
    assert [e.row_count for e in result.evidence] == [0, 0]
    assert result.evidence[1].filter == "지원 기간과 겹치지 않음"


def test_notes_have_no_numbers(make_frames, gen_row):
    """notes는 요약에 옮겨질 수 있으므로 숫자를 담지 않는다(요약 숫자 ⊂ figures 검사와 충돌 방지). 모든 분기를 한 번에 낸다."""
    frames = make_frames(
        [
            gen_row("XA-PV01", "2023-11-01", "0"),  # 영 행
            gen_row("XA-PV01", "2023-11-02", "5"),  # SMP 없음
            gen_row("XA-PV01", "2025-01-01", "3", flag="Y(÷1000)"),  # 보정 행
            # 그 사이 행 없음
        ],
        ["2023-11-01,100", "2025-01-01,100"],
    )
    result = _call(frames, start_date="2023-10-01", end_date="2025-01-01", facility_ids=["XA-PV01"])
    usage = result.usage
    assert (usage.unit_corrected_rows, usage.zero_days, usage.clipped) == (1, 1, True)
    assert usage.missing_days > 0 and usage.excluded_days[0].reason == "smp_missing"
    assert len(result.notes) == 6  # 추정 안내 + 공통 4종 + SMP 제외
    assert not any(any(ch.isdigit() for ch in n) for n in result.notes)


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
@pytest.mark.parametrize(
    ("start", "end", "facilities"),
    [
        ("2023-11-01", "2026-08-31", None),
        ("2024-12-01", "2024-12-31", ["SB-PV01"]),
        ("2025-01-01", "2025-06-30", ["BR-PV01", "BR-PV03", "BR-PV04", "BR-PV05"]),
        ("2026-04-01", "2026-08-31", ["BR-PV06", "BR-PV07"]),
    ],
)
def test_matches_existing_function_and_04_column(start, end, facilities):
    """기존 calculations 함수와 같은 값(회귀 무변), 04 `추정정산액_원`(행마다 정수 반올림) 합과는 반올림 오차 이내."""
    from watt_data.query.calculations import estimated_settlement
    from watt_data.query.frames import load_frames

    frames = load_frames()
    args = {"start_date": start, "end_date": end, **({"facility_ids": facilities} if facilities else {})}
    result = _call(frames, **args)
    ids = set(result.members.included)
    total = _total(result).value
    expected = estimated_settlement(list(frames.generation), list(frames.smp), start, end, list(ids)).value
    assert total == pytest.approx(expected, rel=1e-12)
    rows = [r for r in frames.integrated if r["설비ID"] in ids and start <= r["일자"] <= end]
    assert abs(total - sum(float(r["추정정산액_원"]) for r in rows)) <= 0.5 * len(rows)
    assert result.usage.excluded_days == ()  # 제공 03에는 SMP가 빈 날이 없다
