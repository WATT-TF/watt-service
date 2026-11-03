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


COUNT_ROWS = (
    *ROWS[:2],
    {
        "설비ID": "XA-PV03",
        "사업현황_사업명": "(사업현황 미등재)",
        "발전설비명_원본": "가람별관",
        "발전본부": "가람발전본부",
    },
    ROWS[2],
    {"설비ID": "XB-PV02", "사업현황_사업명": "나래 #2 태양광", "발전설비명_원본": "나래2", "발전본부": "나래발전본부"},
)
COUNT_TABLE = build_aliases(COUNT_ROWS)
GARAM_REGISTERED = ("XA-PV01", "XA-PV02")
GARAM_ALL = (*GARAM_REGISTERED, "XA-PV03")
NARAE = ("XB-PV01", "XB-PV02")


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("가람발전본부 태양광 2기의 합계", GARAM_REGISTERED),
        ("가람 2기 합계", GARAM_REGISTERED),
        ("가람 3기 합계", GARAM_ALL),
        ("가람화력태양광 2기 합계", GARAM_REGISTERED),
        ("나래 태양광 2기의 정산액", NARAE),  # 줄임 이름과 같은 사업명 한 설비로 읽지 않는다
        ("가람·나래 4기 중 최고", (*GARAM_REGISTERED, *NARAE)),
        ("4기 중 최고", (*GARAM_REGISTERED, *NARAE)),
        ("5기 합계", (*GARAM_ALL, *NARAE)),
        ("가람 2기와 나래 2기를 비교", (*GARAM_REGISTERED, *NARAE)),
    ],
)
def test_count_expression_follows_master(question, expected):
    scope = resolve_scope(question, COUNT_TABLE)
    assert scope.counted and set(scope.named) == set(expected) and len(scope.named) == len(expected)
    assert scope.groups == () and not scope.everything


@pytest.mark.parametrize(
    "question",
    [
        "가람 7기 합계",
        "9기 합계",
        "2024년 2분기 가람발전본부 합계",
        "가람발전본부 20기온 조건",
        "XA-PV01 발전량이 4기가와트시 넘는 달",
        "XA-PV01 발전량이 4기가Wh 넘는 달",
        "XA-PV01 발전량이 4기가 넘는 달",
        "2기간 합계",
        "5기 중 4기 합계",
        "가람 2기를 제외한 나래 발전량",
    ],
)
def test_count_that_does_not_match_master_is_not_interpreted(question):
    assert not resolve_scope(question, COUNT_TABLE).counted


def test_without_count_keeps_group_and_all_groups_behaviour():
    assert resolve_scope("가람발전본부 태양광 합계", COUNT_TABLE).groups == ("가람발전본부",)
    assert resolve_scope("가람·나래 합계", COUNT_TABLE).everything


def test_short_name_inside_longer_word_is_not_a_group_count():
    rows = (
        {"설비ID": "XC-PV01", "사업현황_사업명": "다람 #1", "발전본부": "다람발전본부"},
        {"설비ID": "XD-PV01", "사업현황_사업명": "새다람 #1", "발전본부": "새다람발전본부"},
        {"설비ID": "XD-PV02", "사업현황_사업명": "새다람 #2", "발전본부": "새다람발전본부"},
    )
    assert set(resolve_scope("새다람 2기 합계", build_aliases(rows)).named) == {"XD-PV01", "XD-PV02"}


def test_individual_facility_named_with_count_narrows_scope():
    scope = resolve_scope("가람 2기 중 가람 #2의 합계", COUNT_TABLE)
    assert not scope.counted and scope.named == ("XA-PV02",)


def test_count_with_particle_is_read():
    assert resolve_scope("4기는 낸 합계", COUNT_TABLE).counted


def test_unit_number_inside_count_picks_that_facility():
    scope = resolve_scope("가람 2기 중 #2의 합계", COUNT_TABLE)
    assert not scope.counted and scope.named == ("XA-PV02",)


@pytest.mark.parametrize(
    "question",
    ["가람 2기 중 수상형 발전량", "가람 2기 가운데 최고", "5기 중 최고", "가람 2기 외 설비", "가람 2기 뺀 나머지"],
)
def test_words_that_may_narrow_are_not_whole(question):
    assert not resolve_scope(question, COUNT_TABLE).whole


def test_plain_count_is_whole():
    assert resolve_scope("나래 태양광 2기의 정산액", COUNT_TABLE).whole


def test_group_name_inside_a_longer_group_name_is_not_read_as_that_group():
    rows = [
        {"설비ID": "H-1", "발전소명": "다람태양광", "발전본부": "다람발전본부"},
        {"설비ID": "H-2", "발전소명": "새다람태양광", "발전본부": "새다람발전본부"},
    ]
    table = build_aliases(rows)
    assert resolve_scope("새다람발전본부 합계", table).groups == ("새다람발전본부",)
    assert resolve_scope("다람발전본부 합계", table).groups == ("다람발전본부",)
