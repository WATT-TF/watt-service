"""Figure matching boundaries of the scorer (internal policy): tolerance, meaning, global assignment."""

from __future__ import annotations

import itertools
import random

import pytest

from watt_ai.eval.score_match import CONFIRMED, CONFLICT, UNKNOWN, assign, match_figures, value_close

TOL, ZERO = 0.01, 1e-6
PERIOD = {"period_start": "2025-01-01", "period_end": "2025-01-31"}


def _want(key: str, value: float, required: bool = True, **extra) -> dict:
    return {"key": key, "name": key, "unit": "kWh", "required": required, "value": value, **extra}


def _fig(value: float, ref: int = 0, **extra) -> dict:
    return {"name": "x", "value": value, "unit": "kWh", "formula": "f", "source_ref": ref, **extra}


def _answer(figures: list[dict], filters: tuple[str, ...] = ("조건 없음",)) -> dict:
    evidence = [{"source_file": "01", "filter": text, "columns": [], "row_count": 1} for text in filters]
    return {"figures": figures, "evidence": evidence}


def _by_key(result: dict) -> dict:
    return {
        f["key"]: None if f["matched"] is None else (f["matched"]["value"], f["matched"]["meaning"])
        for f in result["figures"]
    }


def _tier(want: list[dict], filter_text: str) -> str:
    """값이 맞는 설비·기간 없는 figure 하나를 evidence 필터로만 판정한 결과."""
    result = match_figures(want, _answer([_fig(1000.0)], (filter_text,)), TOL, ZERO)["figures"][0]
    return CONFLICT if result["matched"] is None and result["conflicts"] else result["matched"]["meaning"]


@pytest.mark.parametrize(
    ("expected", "actual", "ok"),
    [(1000, 1010, True), (1000, 990, True), (1000, 1010.01, False), (1000, 989.9, False),
     (0, 0, True), (0, 1e-7, True), (0, 0.001, False), (-50, -50.5, True)],
)  # fmt: skip
def test_tolerance_boundary_and_zero(expected: float, actual: float, ok: bool):
    assert value_close(expected, actual, TOL, ZERO) is ok


def test_same_value_with_other_facility_or_period_never_matches():
    want = [_want("v", 1000.0, facility_id="BR-PV01", **PERIOD)]
    other_facility = _fig(1000.0, facility_id="BR-PV03", **PERIOD)
    other_period = _fig(1000.0, facility_id="BR-PV01", period_start="2025-02-01", period_end="2025-02-28")
    result = match_figures(want, _answer([other_facility, other_period]), TOL, ZERO)
    assert result["figures"][0]["matched"] is None
    assert len(result["figures"][0]["conflicts"]) == 2


def test_meaning_from_evidence_or_unknown():
    want = [_want("v", 1000.0, facility_id="BR-PV01", **PERIOD)]
    bare = _fig(1000.0)
    confirmed = match_figures(
        want, _answer([bare], ("설비ID == 'BR-PV01' and 2025-01-01 <= 일자 <= 2025-01-31",)), TOL, ZERO
    )
    assert _by_key(confirmed) == {"v": (1000.0, CONFIRMED)}
    unknown = match_figures(want, _answer([bare], ("2025-01-01 <= 일자 <= 2025-01-31",)), TOL, ZERO)
    assert _by_key(unknown) == {"v": (1000.0, UNKNOWN)}


def test_ids_and_dates_followed_by_hangul_are_read():
    want = [_want("v", 1000.0, facility_id="BR-PV01", **PERIOD)]
    text = "설비ID == BR-PV01이고 2025-01-01 <= 일자 <= 2025-01-31인 날"  # ID·날짜 바로 뒤에 한글
    assert _by_key(match_figures(want, _answer([_fig(1000.0)], (text,)), TOL, ZERO)) == {"v": (1000.0, CONFIRMED)}


def test_group_total_needs_the_same_facility_set():
    want = [_want("sum", 500.0, facilities=["BR-PV01", "BR-PV03"], **PERIOD)]
    both = "설비ID in [BR-PV03, BR-PV01] and 2025-01-01 <= 일자 <= 2025-01-31"
    wider = "설비ID in [BR-PV01, BR-PV03, BR-PV04] and 2025-01-01 <= 일자 <= 2025-01-31"
    one = "설비ID in [BR-PV01] and 2025-01-01 <= 일자 <= 2025-01-31"
    assert (
        _by_key(match_figures(want, _answer([_fig(500.0, facility_id="ALL")], (both,)), TOL, ZERO))["sum"][1]
        == CONFIRMED
    )
    assert _by_key(match_figures(want, _answer([_fig(500.0, **PERIOD)], (wider,)), TOL, ZERO))["sum"][1] == UNKNOWN
    excluded = match_figures(want, _answer([_fig(500.0, **PERIOD)], (one,)), TOL, ZERO)["figures"][0]
    assert excluded["matched"] is None and excluded["conflicts"]  # 대상 일부만 명시 → 충돌
    single = match_figures(want, _answer([_fig(500.0, facility_id="BR-PV01", **PERIOD)]), TOL, ZERO)
    assert single["figures"][0]["matched"] is None and single["figures"][0]["conflicts"]


def test_global_assignment_beats_greedy_order():
    # 앞 기대값이 두 값 모두와 가깝다. 순서대로 고르면 뒤 기대값이 남는다
    want = [_want("a", 100.0, **PERIOD), _want("b", 101.5, **PERIOD)]
    figures = [_fig(100.9, **PERIOD), _fig(99.5, **PERIOD)]
    assert _by_key(match_figures(want, _answer(figures), TOL, ZERO)) == {
        "a": (99.5, CONFIRMED),
        "b": (100.9, CONFIRMED),
    }


def test_required_outranks_recommended():
    want = [_want("rec", 100.0, required=False, **PERIOD), _want("req", 100.2, **PERIOD)]
    result = match_figures(want, _answer([_fig(100.1, **PERIOD)]), TOL, ZERO)
    assert _by_key(result) == {"rec": None, "req": (100.1, CONFIRMED)}


def test_figure_order_does_not_change_the_result():
    want = [_want("a", 100.0, **PERIOD), _want("b", 101.5, **PERIOD), _want("c", 300.0, required=False, **PERIOD)]
    figures = [_fig(100.9, **PERIOD), _fig(99.5, **PERIOD), _fig(300.0, **PERIOD), _fig(301.0, **PERIOD)]
    results = {
        tuple(sorted(_by_key(match_figures(want, _answer(list(order)), TOL, ZERO)).items()))
        for order in itertools.permutations(figures)
    }
    assert len(results) == 1


def test_assignment_is_optimal_against_brute_force():
    rng = random.Random(7)
    for _ in range(300):
        rows, cols = rng.randint(1, 4), rng.randint(1, 5)
        weights = [[rng.choice([0, 0, 1, 100, 10**4, 10**6]) for _ in range(cols)] for _ in range(rows)]
        chosen = assign(weights)
        assert len({c for c in chosen if c is not None}) == sum(c is not None for c in chosen)
        got = sum(weights[i][c] for i, c in enumerate(chosen) if c is not None)
        best = 0
        for picks in itertools.product([None, *range(cols)], repeat=rows):
            used = [p for p in picks if p is not None]
            if len(used) == len(set(used)):
                best = max(best, sum(weights[i][p] for i, p in enumerate(picks) if p is not None))
        assert got == best


def test_more_required_matches_beat_one_confirmed_match():
    # 101은 a(설비 해당 없음)에는 확인, b(설비 지정)에는 확인 불가. 99.5는 a에만 가깝고 기간이 없다
    want = [_want("a", 100.0, **PERIOD), _want("b", 102.0, facility_id="BR-PV01", **PERIOD)]
    figures = [_fig(101.0, **PERIOD), _fig(99.5)]
    assert _by_key(match_figures(want, _answer(figures), TOL, ZERO)) == {"a": (99.5, UNKNOWN), "b": (101.0, UNKNOWN)}


@pytest.mark.parametrize(
    ("filter_text", "tier"),
    [
        ("설비ID == 'BR-PV03' and 2025-01-01 <= 일자 <= 2025-01-31", CONFLICT),
        ("설비ID in [BR-PV03, BR-PV04] and 2025-01-01<=일자<=2025-01-31", CONFLICT),
        ("설비ID in [BR-PV01, BR-PV03] and 2025-01-01<=일자<=2025-01-31", UNKNOWN),  # 더 넓음
        ("설비ID != 'BR-PV03' and 2025-01-01<=일자<=2025-01-31", UNKNOWN),  # 해석 불가
        ("설비ID == 'BR-PV01' and 설비ID != 'BR-PV03' and 2025-01-01<=일자<=2025-01-31", UNKNOWN),  # 일부 해석 불가
        ("설비ID == 'BR-PV01' and 2025-01-01<=일자<=2025-01-31 and 일자 != 2025-01-15", UNKNOWN),  # 일부 해석 불가
        ("설비ID == 'BR-PV01' and 2025-02-01 <= 일자 <= 2025-02-28", CONFLICT),
        ("설비ID == 'BR-PV01' and 2025-01-15 <= 일자 <= 2025-02-15", CONFLICT),  # 기대 기간 일부만
        ("설비ID == 'BR-PV01' and 2024-12-01 <= 일자 <= 2025-12-31", UNKNOWN),  # 더 넓음
        ("설비ID == 'BR-PV01' and 일자 == 2025-01-10", CONFLICT),
        ("설비ID == 'BR-PV01' and 일자 ∈ 조건 만족일(02 강수량_mm >= 20)", UNKNOWN),  # 기간 조건 없음
        ("설비ID == 'BR-PV01' and 2025-01-01 <= 일자 <= 2025-01-31", CONFIRMED),
        ("not (설비ID == 'BR-PV03') and 2025-01-01 <= 일자 <= 2025-01-31", UNKNOWN),  # 다른 설비 제외 ≠ 충돌
        ("설비ID NOT IN [BR-PV03] and 2025-01-01 <= 일자 <= 2025-01-31", UNKNOWN),
        ("설비ID == 'BR-PV01' or 2025-01-01 <= 일자 <= 2025-01-31", UNKNOWN),
        ("설비ID == 'BR-PV01' 제외, 2025-01-01 <= 일자 <= 2025-01-31", UNKNOWN),
        ("설비ID == 'BR-PV01' and (2025-01-01 <= 일자 <= 2025-01-31 or 일자 == 2025-02-01)", UNKNOWN),
    ],
)
def test_explicit_evidence_conditions_that_exclude_the_target_conflict(filter_text: str, tier: str):
    want = [_want("v", 1000.0, facility_id="BR-PV01", **PERIOD)]
    assert _tier(want, filter_text) == tier


@pytest.mark.parametrize(
    ("target", "filter_text"),
    [
        ({"facility_id": "BR-PV01"}, "not (설비ID == 'BR-PV01')"),  # BR-PV01 제외
        (PERIOD, "2025-01-01 <= 일자 <= 2025-01-31 and 일자 == '2025-01-01'"),  # 1월 1일만
        ({"facilities": ["BR-PV01", "BR-PV03"]}, "설비ID in [BR-PV01, BR-PV03] and 설비ID == 'BR-PV01'"),
        ({"facility_id": "BR-PV01"}, "설비ID == 'BR-PV01' and 설비ID == 'BR-PV01'"),  # 같은 조건 반복도 확정하지 않음
        (PERIOD, "not (2025-01-01 <= 일자 <= 2025-01-31)"),
        # 부정 표현 없이 조건 밖에 ID·날짜가 있는 경우
        ({"facility_id": "BR-PV01"}, "설비ID == 'BR-PV01', 비교 대상 BR-PV03"),
        (PERIOD, "2025-01-01 <= 일자 <= 2025-01-31 and 일자 < 2025-01-15"),
    ],
)
def test_filters_not_read_in_full_are_never_confirmed(target: dict, filter_text: str):
    # 다른 차원은 "해당 없음"으로 두어 이 필터 하나만으로 판정이 갈리게 한다
    assert _tier([_want("v", 1000.0, **target)], filter_text) == UNKNOWN


def test_huge_integer_values_are_skipped():
    figures = [{"value": 10**400, "unit": "kWh"}, _fig(1000.0, **PERIOD)]
    assert _by_key(match_figures([_want("v", 1000.0, **PERIOD)], _answer(figures), TOL, ZERO)) == {
        "v": (1000.0, CONFIRMED)
    }
