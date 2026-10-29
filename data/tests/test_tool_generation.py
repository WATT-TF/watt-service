"""tools/generation.py `get_generation`: 계산 관례·결측·근거·ToolResult 계약 (합성 데이터 + 기존 함수 회귀)."""

from __future__ import annotations

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import registry
from watt_data.query.common import ToolResult


def _call(frames, **args):
    result = registry.call("get_generation", args, frames)
    assert isinstance(result, ToolResult), result
    return result


def _value(result, label):
    return next(v for v in result.values if v.label == label)


def _ranked(result):
    return [(v.facility_id, v.value, v.rank) for v in result.values if v.rank is not None]


def _has_number(note):
    return any(ch.isdigit() for ch in note)


def test_period_includes_both_ends_only(make_frames, gen_row):
    frames = make_frames(
        [
            gen_row("XA-PV01", "2024-01-31", "100"),  # 기간 전날
            gen_row("XA-PV01", "2024-02-01", "1"),
            gen_row("XA-PV01", "2024-02-15", "2"),
            gen_row("XA-PV01", "2024-02-29", "4"),
            gen_row("XA-PV01", "2024-03-01", "100"),  # 기간 다음 날
        ]
    )
    result = _call(frames, start_date="2024-02", end_date="2024-02", facility_ids=["XA-PV01"])
    total = _value(result, "기간 합계")
    assert total.value == 7.0 and total.unit == "kWh" and total.observed_days == 3
    assert (str(total.period_start), str(total.period_end)) == ("2024-02-01", "2024-02-29")
    assert result.evidence[0].row_count == 3


def test_daily_mean_is_mean_of_daily_facility_sums(make_frames, gen_row):
    # 1일: 10 + 20, 2일: 30(한 설비만). 날짜별 합(30, 30)의 평균 30. 설비-일 평균(20)이 아니다
    frames = make_frames(
        [
            gen_row("XA-PV01", "2024-05-01", "10"),
            gen_row("XB-PV01", "2024-05-01", "20"),
            gen_row("XA-PV01", "2024-05-02", "30"),
            gen_row("XB-PV01", "2024-05-03", "5"),  # XB 데이터 기간을 05-03까지로
        ]
    )
    result = _call(frames, start_date="2024-05-01", end_date="2024-05-02", facility_ids=["XA-PV01", "XB-PV01"])
    mean = _value(result, "일 평균")
    assert mean.value == 30.0 and mean.observed_days == 2
    assert _value(result, "기간 합계").value == 60.0
    assert result.usage.missing_days == 1  # XB-PV01의 05-02 행 없음, 보간하지 않음


def test_zero_counts_as_zero_blank_and_absent_rows_are_missing(make_frames, gen_row):
    frames = make_frames(
        [
            gen_row("XA-PV01", "2024-06-01", "5"),
            gen_row("XA-PV01", "2024-06-02", "0"),  # 0 행: 0으로 포함
            gen_row("XA-PV01", "2024-06-03", ""),  # 빈 값: 0으로 바꾸지 않음
            # 06-04 행 없음
            gen_row("XA-PV01", "2024-06-05", "7"),
        ]
    )
    result = _call(frames, start_date="2024-06-01", end_date="2024-06-05", facility_ids=["XA-PV01"])
    assert _value(result, "기간 합계").value == 12.0
    assert _value(result, "일 평균").value == 4.0  # (5 + 0 + 7) / 3
    assert (result.usage.zero_days, result.usage.missing_days) == (1, 2)
    assert result.evidence[0].row_count == 4  # 읽은 행(빈 값 행 포함)
    assert any("영으로 기록된 행" in n for n in result.notes) and any("보간하지 않음" in n for n in result.notes)


def test_facility_ranking_desc_ties_by_id(make_frames, gen_row):
    frames = make_frames(
        [
            gen_row("XB-PV01", "2024-07-01", "10"),
            gen_row("XA-PV02", "2024-07-01", "10"),
            gen_row("XA-PV01", "2024-07-01", "30"),
        ]
    )
    result = _call(frames, start_date="2024-07-01", end_date="2024-07-01")
    assert _ranked(result) == [("XA-PV01", 30.0, 1), ("XA-PV02", 10.0, 2), ("XB-PV01", 10.0, 3)]


def test_headquarters_group_and_members(make_frames, gen_row):
    # XA-PV02는 2024-08-10부터 데이터가 있다
    frames = make_frames(
        [
            gen_row("XA-PV01", "2024-08-01", "1"),
            gen_row("XA-PV01", "2024-08-15", "1"),
            gen_row("XA-PV02", "2024-08-10", "2"),
            gen_row("XA-PV02", "2024-08-20", "2"),
            gen_row("XB-PV01", "2024-08-01", "100"),
        ]
    )
    early = _call(frames, start_date="2024-08-01", end_date="2024-08-05", facility_ids=["가본부"])
    assert early.members.included == ("XA-PV01",)
    assert [(e.facility_id, e.reason) for e in early.members.excluded] == [("XA-PV02", "no_data_in_period")]
    assert early.usage.facilities == ("XA-PV01", "XA-PV02")  # 질의 대상은 그룹 전체
    assert early.coverage == "full"  # 뺀 설비는 members로 알리고 coverage를 낮추지 않는다
    later = _call(frames, start_date="2024-08-01", end_date="2024-08-31", facility_ids=["가본부"])
    assert later.members.included == ("XA-PV01", "XA-PV02") and later.coverage == "partial"
    assert _value(later, "기간 합계").value == 6.0  # 나본부 설비는 들어가지 않음


def test_install_type_selection_is_reported(make_frames, gen_row):
    frames = make_frames([gen_row("XA-PV02", "2024-09-01", "3")])
    result = _call(frames, start_date="2024-09-01", end_date="2024-09-01", facility_ids=["건물형"])
    assert result.usage.install_type_used and _value(result, "기간 합계").value == 3.0


def test_clipped_period_is_partial(make_frames, gen_row):
    frames = make_frames([gen_row("XA-PV01", "2023-11-01", "4"), gen_row("XA-PV01", "2023-11-02", "6")])
    result = _call(frames, start_date="2023-10-01", end_date="2023-11-02", facility_ids=["XA-PV01"])
    assert result.usage.clipped and result.coverage == "partial"
    assert str(result.usage.start) == "2023-11-01" and _value(result, "기간 합계").value == 10.0
    assert any("잘랐다" in n for n in result.notes)


def test_no_data_is_none_without_values(make_frames, gen_row):
    frames = make_frames([gen_row("XA-PV01", "2024-01-01", "1")])
    result = _call(frames, start_date="2027-01", end_date="2027-02", facility_ids=["XA-PV01"])
    assert result.coverage == "none" and result.values == ()
    assert result.evidence[0].row_count == 0
    assert [e.facility_id for e in result.members.excluded] == ["XA-PV01"]
    only_blank = make_frames([gen_row("XA-PV01", "2024-01-01", "")])
    blank = _call(only_blank, start_date="2024-01-01", end_date="2024-01-01", facility_ids=["XA-PV01"])
    assert blank.coverage == "none" and blank.usage.missing_days == 1  # 빈 값을 0으로 만들지 않는다


def test_evidence_and_result_contract(make_frames, gen_row):
    frames = make_frames([gen_row("XA-PV01", "2024-02-01", "1.5"), gen_row("XB-PV01", "2024-02-01", "2")])
    result = _call(frames, start_date="2024-02-01", end_date="2024-02-01", facility_ids=["XB-PV01", "XA-PV01"])
    evidence = result.evidence[0]
    assert evidence.source_file == "01_보령태양광_발전량_일별.csv"
    assert evidence.filter == "설비ID in [XA-PV01, XB-PV01] and 2024-02-01<=일자<=2024-02-01"
    assert evidence.columns == ("설비ID", "일자", "발전량_kWh") and evidence.row_count == 2
    out = result.to_dict()
    assert out["tool"] == "get_generation" and out["usage"]["metrics"] == ["발전량"]
    assert all(v["unit"] == "kWh" for v in out["values"])
    assert _value(result, "기간 합계").formula == "sum(발전량_kWh)"


def test_unit_corrected_rows_and_raw_basis_diagnosis(make_frames, gen_row):
    frames = make_frames(
        [
            gen_row("XA-PV01", "2024-12-31", "2"),
            gen_row("XA-PV01", "2025-01-01", "3", flag="Y(÷1000)"),  # 원본 3000
            gen_row("XA-PV01", "2025-01-02", "5", flag="Y(÷1000)"),  # 원본 5000
        ]
    )
    period = {"start_date": "2024-12-31", "end_date": "2025-01-02", "facility_ids": ["XA-PV01"]}
    plain = _call(frames, **period)
    assert plain.usage.unit_corrected_rows == 2 and _value(plain, "기간 합계").value == 10.0  # 보정값 그대로
    assert plain.usage.raw_check is None and plain.diagnostics == ()
    raw = _call(frames, **period, value_basis="원본")
    assert raw.usage.raw_check == "ok" and raw.coverage == "full"
    (ratio,) = raw.diagnostics
    assert (ratio.value, ratio.unit, ratio.observed_days) == (1000.0, "배", 2)
    assert ratio.formula == "sum(발전량_원본_kWh) / sum(발전량_kWh) where trim(단위보정) LIKE 'Y%'"
    assert not any(v.unit == "배" for v in raw.values)  # 진단 값은 figures 후보(values)에 없다
    assert _value(raw, "기간 합계").value == 10.0  # 원본 조회에서도 합계는 보정값
    assert raw.evidence[0].columns[-2:] == ("단위보정", "발전량_원본_kWh")


@pytest.mark.parametrize(
    ("rows", "check", "coverage", "note"),
    [
        ([("2024-12-31", "2", "N", None)], "not_applicable", "full", "보정 행이 없어"),
        ([("2025-01-01", "3", "Y(÷1000)", "")], "raw_missing", "partial", "원본 값이 빈"),
        ([("2025-01-01", "0", "Y(÷1000)", "0")], "zero_denominator", "partial", "정의할 수 없다"),
    ],
    ids=["no-corrected-rows", "raw-blank", "corrected-sum-zero"],
)
def test_raw_diagnosis_outcomes_are_reported(make_frames, gen_row, rows, check, coverage, note):
    frames = make_frames([gen_row("XA-PV01", day, kwh, flag=flag, raw=raw) for day, kwh, flag, raw in rows])
    day = rows[0][0]
    result = _call(frames, start_date=day, end_date=day, facility_ids=["XA-PV01"], value_basis="원본")
    assert result.usage.raw_check == check and result.coverage == coverage
    assert result.diagnostics == () and any(note in n for n in result.notes)
    assert not any(_has_number(n) for n in result.notes)
    assert _value(result, "기간 합계").value == float(rows[0][1])  # 보정 합계는 그대로 준다


def test_notes_have_no_numbers(make_frames, gen_row):
    """notes는 요약에 옮겨질 수 있으므로 숫자를 담지 않는다(요약 숫자 ⊂ figures 검사와 충돌 방지)."""
    frames = make_frames(
        [
            gen_row("XA-PV01", "2023-11-01", "0"),  # 영 행
            gen_row("XA-PV01", "2025-01-01", "3", flag="Y(÷1000)", raw=""),  # 보정 행, 원본 빔
            # 2023-11-02~2024-12-31 행 없음
        ]
    )
    result = _call(frames, start_date="2023-10-01", end_date="2025-01-01", facility_ids=["XA-PV01"], value_basis="원본")
    usage = result.usage
    assert (usage.unit_corrected_rows, usage.zero_days, usage.clipped, usage.raw_check) == (1, 1, True, "raw_missing")
    assert usage.missing_days > 0 and len(result.notes) == 5  # notes 분기 전부
    assert not any(_has_number(n) for n in result.notes)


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
def test_matches_existing_generation_functions(start, end, facilities):
    """기존 calculations 함수와 같은 입력에서 같은 값(회귀 무변). 기간·설비는 데이터 범위로 고른 일반 조합이다."""
    from watt_data.query.calculations import daily_generation_average, generation_sum, rank_facilities
    from watt_data.query.frames import load_frames

    frames = load_frames()
    args = {"start_date": start, "end_date": end, **({"facility_ids": facilities} if facilities else {})}
    result = _call(frames, **args)
    ids = list(result.members.included)
    rows = list(frames.generation)
    assert _value(result, "기간 합계").value == generation_sum(rows, start, end, ids).value
    assert _value(result, "일 평균").value == daily_generation_average(rows, start, end, ids).value
    assert [(f, v) for f, v, _ in _ranked(result)] == list(rank_facilities(rows, start, end, None, ids).value)


def test_nan_generation_value_is_missing_not_summed(make_frames, gen_row):
    """제공 파일에 NaN 문자열이 와도 합계를 NaN으로 만들지 않고 결측으로 뺀다(csv_io.number)."""
    rows = [gen_row("XA-PV01", "2024-05-01", "5"), gen_row("XA-PV01", "2024-05-02", "NaN")]
    result = _call(make_frames(rows), start_date="2024-05-01", end_date="2024-05-02", facility_ids=["XA-PV01"])
    assert _value(result, "기간 합계").value == 5.0
    assert result.usage.missing_days == 1
