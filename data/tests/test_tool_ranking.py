"""tools/ranking.py `get_daily_ranking`: 정렬·동률·n 범위·설비 합산·이용률·정산액 (합성 입력).

합성 데이터만 쓴다(공개 질문 원문·ID·정답값 없음). 설비는 conftest의 XA-PV01·XA-PV02·XB-PV01이다.
"""

from __future__ import annotations

from datetime import date

import pytest

from watt_data.query import registry
from watt_data.query.common import ToolResult
from watt_data.query.tools.capacity import NOTE_UTIL_BLANK
from watt_data.query.tools.daily_notes import NOTE_NO_ROWS, NOTE_PARTIAL_DAY
from watt_data.query.tools.ranking import NOTE_FEWER, NOTE_TIE
from watt_data.query.tools.settlement import NOTE_SMP_MISSING

SMP_COL = "SMP_주간평균_07to18"
ONE = ["XA-PV01"]


def _call(frames, **args):
    args = {"start_date": "2024-07-01", "end_date": "2024-07-05", **args}
    result = registry.call("get_daily_ranking", args, frames)
    assert isinstance(result, ToolResult), result
    return result


def _ranked(result):
    return [(v.label, v.value, v.rank) for v in result.values]


def _excluded(result):
    return [(e.reason, e.days) for e in result.usage.excluded_days]


def _row(facility_id, day, kwh, util="0.1", flag="N", capacity="100"):
    """이용률을 고를 수 있는 01 한 행."""
    return f"{facility_id},이름,본부,지상형,{day},{capacity},{kwh},{util},{flag},{kwh},"


def _single(make_frames, gen_row, values):
    """XA-PV01 하루 값 {일: kWh} (2024-07-일)."""
    return make_frames([gen_row("XA-PV01", f"2024-07-{day}", kwh) for day, kwh in values.items()])


def test_top_and_bottom_order_rank_and_row_shape(make_frames, gen_row):
    frames = _single(make_frames, gen_row, {"01": "5", "02": "9", "03": "1", "04": "9", "05": "7"})
    top = _call(frames, metric="발전량", facility_ids=ONE, n=3)
    assert _ranked(top) == [
        ("2024-07-02", 9.0, 1),
        ("2024-07-04", 9.0, 2),
        ("2024-07-05", 7.0, 3),
    ]  # 동률은 날짜 오름차순
    bottom = _call(frames, metric="발전량", facility_ids=ONE, order="bottom", n=2)
    assert _ranked(bottom) == [("2024-07-03", 1.0, 1), ("2024-07-01", 5.0, 2)]
    row = top.values[0]
    assert (row.period_start, row.period_end, row.observed_days) == (date(2024, 7, 2), date(2024, 7, 2), 1)
    assert (row.unit, row.facility_id, row.formula) == ("kWh", None, "sum(발전량_kWh) by 일자")
    assert top.coverage == "full" and top.members is not None


def test_default_order_is_top_and_default_n_is_ten(make_frames, gen_row):
    frames = make_frames([gen_row("XA-PV01", f"2024-07-{day:02d}", str(day)) for day in range(1, 13)])
    result = _call(frames, metric="발전량", end_date="2024-07-12")
    assert [label[-2:] for label, _, _ in _ranked(result)] == [f"{day:02d}" for day in range(12, 2, -1)]


def test_tie_at_the_cut_takes_the_earlier_date_and_says_so(make_frames, gen_row):
    tied = _call(
        _single(make_frames, gen_row, {"01": "5", "02": "5", "03": "5", "04": "1"}),
        metric="발전량",
        facility_ids=ONE,
        n=2,
    )
    assert [label for label, _, _ in _ranked(tied)] == ["2024-07-01", "2024-07-02"] and NOTE_TIE in tied.notes
    clear = _call(
        _single(make_frames, gen_row, {"01": "5", "02": "4", "03": "3"}), metric="발전량", facility_ids=ONE, n=2
    )
    assert NOTE_TIE not in clear.notes


def test_fewer_days_than_n_returns_what_exists(make_frames, gen_row):
    frames = _single(make_frames, gen_row, {"01": "1", "02": "2", "03": "3"})
    few = _call(frames, metric="발전량", facility_ids=ONE, end_date="2024-07-03", n=10)
    assert len(few.values) == 3 and few.coverage == "full" and NOTE_FEWER in few.notes
    exact = _call(frames, metric="발전량", facility_ids=ONE, end_date="2024-07-03", n=3)
    assert len(exact.values) == 3 and NOTE_FEWER not in exact.notes


def test_n_bounds_are_checked_by_the_declaration(make_frames, gen_row):
    frames = _single(make_frames, gen_row, {"01": "1"})
    for n in (0, 32):
        error = registry.call(
            "get_daily_ranking", {"metric": "발전량", "start_date": "2024-07", "end_date": "2024-07", "n": n}, frames
        )
        assert error.code == "bad_arguments" and error.field == "n"
    thirty_one = _call(frames, metric="발전량", start_date="2024-07-01", end_date="2024-07-31", n=31)
    assert len(thirty_one.values) == 1


def test_recorded_zero_is_a_value_not_missing(make_frames, gen_row):
    frames = _single(make_frames, gen_row, {"01": "0", "02": "3"})
    result = _call(frames, metric="발전량", facility_ids=ONE, order="bottom", n=1, end_date="2024-07-02")
    assert _ranked(result) == [("2024-07-01", 0.0, 1)] and result.usage.zero_days == 1
    assert result.usage.used_facilities == ("XA-PV01",) and result.coverage == "full"


def test_group_day_with_a_missing_facility_row_keeps_the_present_rows(make_frames, gen_row):
    # 주최 측 회신(2026-10-29): 07-03은 XB-PV01 행이 없지만 있는 행(5)만 더해 순위에 넣고, 빠진 설비를 행에 남긴다
    rows = [gen_row("XA-PV01", f"2024-07-0{day}", "5") for day in (1, 2, 3, 4)]
    rows += [gen_row("XB-PV01", f"2024-07-0{day}", kwh) for day, kwh in (("1", "1"), ("2", "2"), ("4", "3"))]
    result = _call(
        make_frames(rows), metric="발전량", end_date="2024-07-04", order="bottom", facility_ids=["XA-PV01", "XB-PV01"]
    )
    assert _ranked(result) == [
        ("2024-07-03", 5.0, 1),
        ("2024-07-01", 6.0, 2),
        ("2024-07-02", 7.0, 3),
        ("2024-07-04", 8.0, 4),
    ]
    assert [v.missing_facilities for v in result.values] == [("XB-PV01",), (), (), ()]
    assert _excluded(result) == [] and result.usage.missing_days == 1 and NOTE_PARTIAL_DAY in result.notes


def test_blank_generation_value_counts_as_zero_in_the_day_sum(make_frames, gen_row):
    # 데이터사전 "결측 행은 합계에 포함(0)": 값이 빈 행도 행이 있으므로 그날은 0인 후보다. 결측 설비-일로는 센다
    frames = make_frames([gen_row("XA-PV01", "2024-07-01", "5"), gen_row("XA-PV01", "2024-07-02", "")])
    result = _call(frames, metric="발전량", facility_ids=ONE, end_date="2024-07-02", order="bottom")
    assert _ranked(result) == [("2024-07-02", 0.0, 1), ("2024-07-01", 5.0, 2)] and _excluded(result) == []
    assert result.usage.missing_days == 1 and result.usage.zero_days == 0  # 빈 값은 영으로 기록된 행이 아니다
    assert result.values[0].missing_facilities == ()  # 행은 있다


def test_day_without_any_target_row_is_left_out_not_filled_with_zero(make_frames, gen_row):
    rows = [
        gen_row("XA-PV01", "2024-07-01", "5"),
        gen_row("XB-PV01", "2024-07-01", "1"),
        gen_row("XA-PV01", "2024-07-03", "2"),
    ]
    rows += [gen_row("XB-PV01", "2024-07-03", "2")]
    result = _call(make_frames(rows), metric="발전량", end_date="2024-07-03", facility_ids=["XA-PV01", "XB-PV01"])
    assert [label for label, _, _ in _ranked(result)] == ["2024-07-01", "2024-07-03"]  # 07-02는 두 설비 행 모두 없음
    assert _excluded(result) == [("generation_missing", 1)] and result.usage.missing_days == 2
    assert NOTE_NO_ROWS in result.notes


def test_facility_that_has_not_started_does_not_make_earlier_days_incomplete(make_frames, gen_row):
    rows = [gen_row("XA-PV01", f"2024-07-0{day}", "5") for day in (1, 2, 3, 4)]
    rows += [gen_row("XA-PV02", f"2024-07-0{day}", "2") for day in (3, 4)]  # 07-03부터 데이터가 있는 설비
    result = _call(make_frames(rows), metric="발전량", end_date="2024-07-04", facility_ids=["XA-PV01", "XA-PV02"])
    assert _ranked(result) == [
        ("2024-07-03", 7.0, 1),
        ("2024-07-04", 7.0, 2),
        ("2024-07-01", 5.0, 3),
        ("2024-07-02", 5.0, 4),
    ]
    assert _excluded(result) == []


def test_utilization_is_the_daily_mean_of_the_rows_that_exist(make_frames):
    rows = [
        _row("XA-PV01", "2024-07-01", "5", "0.1"),
        _row("XB-PV01", "2024-07-01", "5", "0.3"),
        _row("XA-PV01", "2024-07-02", "5", "0.5"),  # XB-PV01 행 없음: 있는 행의 평균(50)이며 날을 빼지 않는다
        _row("XA-PV01", "2024-07-03", "5", ""),  # 이용률이 빈 행은 평균에서 뺀다
        _row("XB-PV01", "2024-07-03", "5", "0.2"),
    ]
    result = _call(make_frames(rows), metric="이용률", end_date="2024-07-03", facility_ids=["XA-PV01", "XB-PV01"])
    labels = [(label, pytest.approx(value), rank) for label, value, rank in _ranked(result)]
    assert labels == [
        ("2024-07-02", pytest.approx(50.0), 1),
        ("2024-07-01", pytest.approx(20.0), 2),
        ("2024-07-03", pytest.approx(20.0), 3),
    ]
    assert result.values[0].unit == "%" and result.values[0].formula.startswith("mean(이용률) × 100")
    assert _excluded(result) == [("metric_missing", 1)] and result.usage.missing_days == 1  # 행 없는 설비-일
    assert result.coverage == "partial" and NOTE_UTIL_BLANK in result.notes


def test_settlement_is_the_daily_product_summed_and_skips_days_without_smp(make_frames, gen_row, smp_row):
    rows = [gen_row("XA-PV01", f"2024-07-0{day}", kwh) for day, kwh in (("1", "10"), ("2", "20"), ("3", "5"))]
    rows += [gen_row("XB-PV01", f"2024-07-0{day}", "1") for day in (1, 2, 3)]
    smp = [smp_row("2024-07-01", {SMP_COL: "100"}), smp_row("2024-07-02", {SMP_COL: "200"})]  # 07-03은 SMP 없음
    result = _call(make_frames(rows, smp), metric="추정정산액", end_date="2024-07-03")
    assert _ranked(result) == [("2024-07-02", 4200.0, 1), ("2024-07-01", 1100.0, 2)]  # (20+1)×200, (10+1)×100
    assert _excluded(result) == [("smp_missing", 1)] and NOTE_SMP_MISSING in result.notes
    assert [e.source_file[:2] for e in result.evidence] == ["01", "03"] and result.coverage == "partial"
    assert result.values[0].unit == "원" and "SMP_주간평균_07to18" in result.values[0].formula
