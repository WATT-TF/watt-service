"""결정론적 헬퍼(`core.hints`): 별칭표·설비 해석·기간 파싱. 합성 설비마스터 행만 쓴다(제공 원본 불필요)."""

from __future__ import annotations

from datetime import date

import pytest

from watt_ai.core.hints import (
    PeriodHint,
    build_aliases,
    clamp,
    compact,
    outside,
    parse_period,
    resolve_facilities,
)

ROWS = (
    {"설비ID": "AA-PV02", "사업현황_사업명": "보령 #2 태양광", "발전설비명_원본": "가상 2호 발전"},
    {"설비ID": "AA-PV12", "사업현황_사업명": "보령 #12 태양광", "발전설비명_원본": "가상 12호 발전"},
    {"설비ID": "BB-PV01", "사업현황_사업명": "", "발전설비명_원본": "합성 해안 태양광"},
    {"설비ID": " ", "사업현황_사업명": "빈 ID 행", "발전설비명_원본": ""},
)


@pytest.fixture
def table():
    return build_aliases(ROWS)


def test_compact_ignores_width_case_spaces_and_separators():
    assert compact("ＡＡ-pv 02") == compact("aa_PV#02") == "aapv02"
    assert compact("보령 (#2)·태양광") == "보령2태양광"


def test_build_aliases_uses_master_names_and_unit_number_forms(table):
    assert set(table.names) == {"AA-PV02", "AA-PV12", "BB-PV01"}  # 빈 ID 행은 건너뜀
    assert table.names["BB-PV01"] == "합성 해안 태양광"  # 사업명이 비면 원본 설비명
    for alias in ("aa-pv02", "보령 #2 태양광", "가상 2호 발전", "보령 #2", "보령2호기", "보령#2"):
        assert table.aliases[compact(alias)] == "AA-PV02"
    assert table.aliases[compact("합성 해안")] == "BB-PV01"  # 표시 이름에서 "태양광"을 뺀 형태


def test_alias_table_is_read_only(table):
    with pytest.raises(TypeError):
        table.aliases["x"] = "y"  # type: ignore[index]


def test_resolve_keeps_order_of_appearance_and_prefers_longer_alias(table):
    assert resolve_facilities("합성 해안 설비와 보령 2호기를 비교", table) == ("BB-PV01", "AA-PV02")
    # "보령12"가 "보령1…"류 짧은 별칭에 가려지지 않는다
    assert resolve_facilities("보령 #12 발전량", table) == ("AA-PV12",)
    assert resolve_facilities("보령 2호기, 보령 #2 다시", table) == ("AA-PV02",)
    assert resolve_facilities("설비 언급 없음", table) == ()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2025년 8월 합계", PeriodHint(date(2025, 8, 1), date(2025, 8, 31))),
        ("2024-02 값", PeriodHint(date(2024, 2, 1), date(2024, 2, 29))),  # 윤년 말일
        ("2024년 12월", PeriodHint(date(2024, 12, 1), date(2024, 12, 31))),
        ("2024-06-15 하루", PeriodHint(date(2024, 6, 15), date(2024, 6, 15))),
        ("２０２５．３．５", PeriodHint(date(2025, 3, 5), date(2025, 3, 5))),  # 전각 숫자
        ("2025년 5월부터 2024년 3월까지", PeriodHint(date(2024, 3, 1), date(2025, 5, 31))),  # 순서 무관
        ("2024년 전체", PeriodHint(date(2024, 1, 1), date(2024, 12, 31))),
        ("2022년과 2024년", PeriodHint()),  # 연도만 둘이면 기간을 정하지 않는다
        ("날짜 없음", PeriodHint()),
        ("2025년 2월 30일", PeriodHint(error="invalid_date")),
        ("2025년 13월", PeriodHint(error="invalid_date")),
    ],
)
def test_parse_period(text, expected):
    assert parse_period(text) == expected


def test_month_end_not_applied_when_question_names_a_day():
    # 마지막 표현이 월까지만이어도 질문에 "N일"이 있으면 끝을 말일로 늘리지 않는다
    assert parse_period("2024년 5월 10일부터 2024년 6월") == PeriodHint(date(2024, 5, 10), date(2024, 6, 1))


def test_outside_and_clamp_against_range():
    lo, hi = date(2024, 1, 1), date(2024, 12, 31)
    assert outside(date(2025, 1, 1), date(2025, 2, 1), lo, hi)
    assert outside(date(2023, 1, 1), date(2023, 12, 31), lo, hi)
    assert not outside(date(2023, 6, 1), date(2024, 1, 1), lo, hi)
    assert clamp(date(2023, 6, 1), date(2025, 6, 1), lo, hi) == (lo, hi)
    assert clamp(date(2024, 3, 1), date(2024, 4, 1), lo, hi) == (date(2024, 3, 1), date(2024, 4, 1))
