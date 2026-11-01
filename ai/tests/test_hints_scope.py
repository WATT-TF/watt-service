"""설비 범위 해석(`hints.resolve_scope`)과 연도 부분 기간. 합성 본부·설비만 쓴다(제공 원본 불필요)."""

from __future__ import annotations

from datetime import date

import pytest

from watt_ai.core.hints import FacilityScope, PeriodHint, build_aliases, parse_period, resolve_facilities, resolve_scope

ROWS = (
    {
        "설비ID": "XA-PV01",
        "사업현황_사업명": "가람 #1 태양광",
        "발전설비명_원본": "가람태양광#1",
        "발전본부": "가람발전본부",
    },
    {
        "설비ID": "XA-PV02",
        "사업현황_사업명": "가람 #2 태양광",
        "발전설비명_원본": "가람태양광#2",
        "발전본부": "가람발전본부",
    },
    {
        "설비ID": "XB-PV01",
        "사업현황_사업명": "나래 태양광",
        "발전설비명_원본": "나래태양광",
        "발전본부": "나래발전본부",
    },
)
TABLE = build_aliases(ROWS)


def test_groups_come_from_master_headquarters():
    assert dict(TABLE.groups) == {"가람발전본부": ("XA-PV01", "XA-PV02"), "나래발전본부": ("XB-PV01",)}


def test_headquarters_name_is_a_group_not_its_short_alias():
    scope = resolve_scope("나래발전본부 설비들의 작년 합계", TABLE)
    assert scope == FacilityScope(groups=("나래발전본부",))
    assert resolve_facilities("나래발전본부 설비들의 작년 합계", TABLE) == ("XB-PV01",)


@pytest.mark.parametrize("joined", ["가람·나래", "나래, 가람", "가람과 나래", "가람 및 나래"])
def test_listing_every_headquarters_means_all_facilities(joined):
    """줄임 이름 '나래'는 한 설비의 별칭이기도 하지만, 모든 본부를 나란히 적으면 전체 설비다."""
    assert resolve_scope(f"{joined} 태양광 전부의 하루 값", TABLE) == FacilityScope(everything=True)
    assert resolve_facilities(f"{joined} 태양광 전부의 하루 값", TABLE) == ()


def test_single_short_name_stays_a_facility_alias():
    assert resolve_scope("나래 태양광 이번 달", TABLE) == FacilityScope(named=("XB-PV01",))


def test_group_and_named_facility_together():
    scope = resolve_scope("가람발전본부와 나래 태양광 비교", TABLE)
    assert scope.groups == ("가람발전본부",) and scope.named == ("XB-PV01",) and not scope.everything


def test_rows_without_headquarters_have_no_groups():
    table = build_aliases([{"설비ID": "Z-1", "사업현황_사업명": "제타 태양광"}])
    assert dict(table.groups) == {} and resolve_scope("제타 태양광", table).named == ("Z-1",)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2025년 상반기 합계", PeriodHint(date(2025, 1, 1), date(2025, 6, 30))),
        ("2024년 하반기", PeriodHint(date(2024, 7, 1), date(2024, 12, 31))),
        ("2024년 1분기", PeriodHint(date(2024, 1, 1), date(2024, 3, 31))),
        ("2023년 4 분기", PeriodHint(date(2023, 10, 1), date(2023, 12, 31))),
        ("2024년 전체", PeriodHint(date(2024, 1, 1), date(2024, 12, 31))),
    ],
)
def test_year_parts(text, expected):
    assert parse_period(text) == expected


def test_month_numbers_counts_bare_months():
    from watt_ai.core.hints import month_numbers

    assert month_numbers("2025년 6월과 7월 비교") == {6, 7}
    assert month_numbers("2024년 6월 15일 하루") == {6}
    assert month_numbers("2024년 한 해") == frozenset()
