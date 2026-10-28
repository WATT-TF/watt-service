"""query.selection: 기간 해석·자르기, 설비 펼침, members (합성 마스터)."""

from datetime import date

import pytest

from watt_data.query.common import ToolError
from watt_data.query.selection import (
    SUPPORTED_END,
    SUPPORTED_START,
    FacilityInfo,
    Period,
    clip,
    expand_facilities,
    overlap,
    parse_period,
    split_members,
)

MASTER = (
    FacilityInfo("XA-PV01", "가나태양광#1", "가나 #1 태양광", "가본부", "지상형"),
    FacilityInfo("XA-PV02", "가나 수상태양광", "가나 수상", "가본부", "수상형"),
    FacilityInfo("XB-PV01", "다라 태양광", "", "나본부", "건물형"),
)


def test_parse_period_day_and_month():
    assert parse_period("2024-02-03", "2024-02-05") == Period(date(2024, 2, 3), date(2024, 2, 5))
    assert parse_period("2024-02", "2024-02") == Period(date(2024, 2, 1), date(2024, 2, 29))  # 윤년 말일
    assert parse_period("2023-11", "2024-01-15") == Period(date(2023, 11, 1), date(2024, 1, 15))
    assert Period(date(2024, 2, 1), date(2024, 2, 29)).days == 29


@pytest.mark.parametrize(
    ("start", "end", "code", "field"),
    [
        ("2024-13", "2024-12", "bad_date", "start_date"),
        ("2024-02-30", "2024-03-01", "bad_date", "start_date"),
        ("2024-01-01", "2024/02/01", "bad_date", "end_date"),
        ("2024-03-01", "2024-02-01", "reversed_period", "start_date"),
    ],
)
def test_parse_period_errors(start, end, code, field):
    error = parse_period(start, end)
    assert isinstance(error, ToolError) and error.code == code and error.field == field


def test_clip_to_supported_range():
    inside = Period(date(2024, 1, 1), date(2024, 1, 31))
    assert clip(inside) == (inside, False)
    window, clipped = clip(Period(date(2023, 10, 1), date(2023, 11, 30)))
    assert window == Period(SUPPORTED_START, date(2023, 11, 30)) and clipped
    window, clipped = clip(Period(date(2026, 8, 1), date(2026, 12, 31)))
    assert window == Period(date(2026, 8, 1), SUPPORTED_END) and clipped
    assert clip(Period(date(2027, 1, 1), date(2027, 1, 31))) == (None, True)


def test_overlap_full_partial_none():
    period = Period(date(2024, 3, 1), date(2024, 3, 31))
    assert overlap(date(2024, 1, 1), date(2024, 12, 31), period) == "full"
    assert overlap(date(2024, 3, 15), date(2024, 12, 31), period) == "partial"  # 늦게 시작
    assert overlap(date(2024, 1, 1), date(2024, 3, 10), period) == "partial"  # 일찍 끝남
    assert overlap(date(2024, 4, 1), date(2024, 12, 31), period) == "none"


def test_expand_all_when_omitted():
    assert expand_facilities(None, MASTER).facility_ids == ("XA-PV01", "XA-PV02", "XB-PV01")
    assert expand_facilities([], MASTER).facility_ids == ("XA-PV01", "XA-PV02", "XB-PV01")


def test_expand_by_id_name_project_ignoring_spacing_and_case():
    assert expand_facilities(["xa-pv02"], MASTER).facility_ids == ("XA-PV02",)
    assert expand_facilities(["가나태양광 #1"], MASTER).facility_ids == ("XA-PV01",)
    assert expand_facilities(["가나 수상"], MASTER).facility_ids == ("XA-PV02",)


def test_expand_groups_in_master_order_without_duplicates():
    selection = expand_facilities(["XB-PV01", "가본부", "XA-PV01"], MASTER)
    assert selection.facility_ids == ("XA-PV01", "XA-PV02", "XB-PV01")
    assert selection.install_type_used is False


def test_expand_install_type_is_flagged():
    selection = expand_facilities(["수상형"], MASTER)
    assert selection.facility_ids == ("XA-PV02",) and selection.install_type_used is True


@pytest.mark.parametrize("item", ["없는설비", "", "가"])
def test_unknown_facility_is_an_error_not_a_guess(item):
    error = expand_facilities([item], MASTER)
    assert isinstance(error, ToolError) and error.code == "unknown_facility"
    assert "XA-PV01" in error.valid and "가본부" in error.valid and "건물형" in error.valid


def test_empty_project_name_never_matches():
    error = expand_facilities(["가나 #1 태양광", ""], MASTER)
    assert isinstance(error, ToolError)  # 빈 이름은 XB-PV01의 빈 사업명과 맞지 않는다


def test_split_members_excludes_facilities_without_data():
    periods = {"XA-PV01": (date(2024, 1, 1), date(2024, 12, 31)), "XB-PV01": (date(2024, 6, 1), date(2024, 12, 31))}
    window = Period(date(2024, 5, 1), date(2024, 6, 30))
    members, parts = split_members(("XA-PV01", "XA-PV02", "XB-PV01"), periods, window)
    assert members.included == ("XA-PV01", "XB-PV01")
    assert [(e.facility_id, e.reason) for e in members.excluded] == [("XA-PV02", "no_data_in_period")]
    assert parts == ("full", "partial")


def test_split_members_before_data_start_and_outside_range():
    periods = {"XB-PV01": (date(2024, 6, 1), date(2024, 12, 31))}
    members, parts = split_members(("XB-PV01",), periods, Period(date(2024, 1, 1), date(2024, 1, 31)))
    assert members.included == () and parts == ()
    members, _ = split_members(("XB-PV01",), periods, None)
    assert [e.facility_id for e in members.excluded] == ["XB-PV01"]
