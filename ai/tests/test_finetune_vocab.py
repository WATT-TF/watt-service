"""생성 재료: 이름 변형 규칙, 기간 표현 → 인자 변환."""

import random
from datetime import date

import pytest

from watt_ai.ext.finetune.periods import sample_outside, sample_period
from watt_ai.ext.finetune.vocab import build_vocabulary, headquarters_short, name_variants
from watt_data.query.selection import FacilityInfo


def test_name_variants_apply_generic_rules_only():
    assert name_variants("가람태양광#3") == ["가람태양광#3", "가람태양광 #3", "가람태양광 3호", "가람태양광3호"]
    assert name_variants("나래 #2 태양광") == ["나래 #2 태양광", "나래#2태양광", "나래 2호 태양광", "나래2호태양광"]
    assert name_variants("") == []


def test_headquarters_short():
    assert headquarters_short("가람발전본부") == "가람"
    assert headquarters_short("가람") == "가람"


def test_vocabulary_keeps_id_first_and_skips_facilities_without_rows():
    infos = [
        FacilityInfo("AA-X01", "가람#1", "가람 #1 태양광", "가람발전본부", "지상형"),
        FacilityInfo("AA-X09", "빈설비", "", "가람발전본부", "지상형"),
    ]
    vocab = build_vocabulary(infos, {"AA-X01": (date(2024, 1, 1), date(2024, 12, 31))}, [])
    (facility,) = vocab.facilities
    assert facility.aliases[0] == "AA-X01" and "가람 #1 태양광" in facility.aliases
    assert vocab.headquarters == ("가람발전본부",) and vocab.install_types == ("지상형",)


@pytest.mark.parametrize("span", ["any", "multi", "months", "day"])
def test_periods_stay_inside_window_and_match_argument_format(span):
    rng = random.Random(0)
    lo, hi = date(2023, 11, 1), date(2026, 8, 31)
    for _ in range(300):
        p = sample_period(rng, lo, hi, span)
        assert lo <= p.first <= p.last <= hi
        assert len(p.start) == len(p.end) and len(p.start) in (7, 10)
        if span == "day":
            assert p.first == p.last
        if span == "months":
            assert (p.last.year - p.first.year) * 12 + p.last.month - p.first.month >= 1


def test_outside_periods_never_touch_supported_range():
    rng = random.Random(1)
    supported = (date(2023, 11, 1), date(2026, 8, 31))
    for _ in range(300):
        p = sample_outside(rng, supported)
        assert p.last < supported[0] or p.first > supported[1]
