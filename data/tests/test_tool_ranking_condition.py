"""조건 묶음(condition.py)과 `get_daily_ranking`: 연산자·근거·플래그·판정기 계약·notes 규칙 (합성 + 실제 데이터).

합성 데이터만 쓴다(공개 질문 원문·ID·정답값 없음).
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import metrics as m
from watt_data.query import registry
from watt_data.query.common import ToolResult
from watt_data.query.condition import (
    NOTE_CONDITION_MISSING,
    NOTE_NO_MATCH,
    Condition,
    condition_days,
    condition_from,
)
from watt_data.query.judgement import CallRecord, judge
from watt_data.query.selection import Period

IRR, TEMP, SNOW = "일사합_MJm2", "평균기온_C", "적설최대_cm"
SMP_COL = "SMP_주간평균_07to18"
ONE = ["XA-PV01"]
IRRADIANCE = {"1": "10", "2": "12", "3": "8", "4": "10", "5": ""}  # 07-05 일사 빔


def _call(frames, **args):
    args = {"start_date": "2024-07-01", "end_date": "2024-07-05", **args}
    result = registry.call("get_daily_ranking", args, frames)
    assert isinstance(result, ToolResult), result
    return result


def _labels(result):
    return sorted(v.label[-2:] for v in result.values)


def _excluded(result):
    return [(e.reason, e.days) for e in result.usage.excluded_days]


@pytest.fixture
def frames(make_frames, gen_row, weather_row, smp_row):
    gen = [gen_row("XA-PV01", f"2024-07-0{d}", str(d)) for d in range(1, 6)]  # 발전량 1~5
    gen += [gen_row("XA-PV01", "2023-11-01", "1"), gen_row("XA-PV01", "2026-08-31", "1")]  # 짧은 이력 설비가 아니게
    weather = [
        weather_row(f"2024-07-0{d}", {IRR: v, TEMP: str(15 + int(d)), SNOW: "2" if d == "2" else ""})
        for d, v in IRRADIANCE.items()
    ]
    smp = [smp_row(f"2024-07-0{d}", {SMP_COL: str(100 + d)}) for d in range(1, 5)]
    return make_frames(gen, smp, weather)


# ── 조건 모듈 ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("operator", "expected"),
    [(">=", ["01", "02", "04"]), (">", ["02"]), ("<=", ["01", "03", "04"]), ("<", ["03"])],
)
def test_operators_select_days_and_missing_condition_days_are_neither(frames, operator, expected):
    result = _call(
        frames, metric="발전량", facility_ids=ONE, n=31, condition_metric="일사량", operator=operator, threshold=10
    )
    assert _labels(result) == expected
    assert _excluded(result) == [("condition_missing", 1)]  # 07-05는 조건 값이 없어 어느 쪽도 아니다
    assert result.coverage == "partial" and NOTE_CONDITION_MISSING in result.notes


def test_condition_is_recorded_in_evidence_and_usage(frames):
    result = _call(frames, metric="발전량", facility_ids=ONE, condition_metric="일사량", operator=">=", threshold=10.5)
    # 근거 = [대상(조건 만족일의 행만), 조건 만족일, 조건 값이 있는 날]. row_count = filter가 선택하는 원천 행 수
    target, matched, judged = result.evidence
    period = "2024-07-01<=일자<=2024-07-05"
    assert target.source_file.startswith("01") and target.row_count == 1  # 만족일 07-02 하루의 행
    assert target.filter.endswith(f"and {period} and 일자 ∈ 조건 만족일(02 {IRR} >= 10.5)")
    assert (matched.filter, matched.columns, matched.row_count) == (f"{period} and {IRR} >= 10.5", ("일자", IRR), 1)
    assert (judged.filter, judged.row_count) == (f"{period} and {IRR} 값 있음", 4)  # 07-05는 값이 빔
    assert result.usage.metrics == ("발전량", "일사량")
    whole = _call(frames, metric="발전량", facility_ids=ONE, condition_metric="일사량", operator=">=", threshold=10)
    assert whole.evidence[1].filter.endswith(f"{IRR} >= 10")  # 10.0이 아니라 10


@pytest.mark.parametrize(
    ("condition_metric", "weather", "irradiance"),
    [("일사량", True, True), ("평균기온", True, False), ("SMP", False, False)],
)
def test_condition_metric_sets_the_weather_flags(frames, condition_metric, weather, irradiance):
    result = _call(
        frames, metric="발전량", facility_ids=ONE, condition_metric=condition_metric, operator=">=", threshold=0
    )
    assert (result.usage.weather_requested, result.usage.irradiance_requested) == (weather, irradiance)


def test_condition_runs_before_the_exclusion_counts(make_frames, gen_row, weather_row):
    # 조건(기온 ≥ 20)을 통과한 날만 효율 제외 일수에 센다. 07-02는 일사가 없지만 조건 탈락이라 세지 않는다
    gen = [gen_row("XA-PV01", f"2024-07-0{d}", "10") for d in (1, 2, 3)]
    weather = [
        weather_row("2024-07-01", {IRR: "10", TEMP: "25"}),
        weather_row("2024-07-02", {IRR: "", TEMP: "5"}),
        weather_row("2024-07-03", {IRR: "0", TEMP: "25"}),
    ]
    result = _call(
        make_frames(gen, weather_rows=weather),
        metric="kwh_per_mj",
        facility_ids=ONE,
        end_date="2024-07-03",
        condition_metric="평균기온",
        operator=">=",
        threshold=20,
    )
    assert _labels(result) == ["01"] and _excluded(result) == [("irradiance_zero", 1)]


def test_snow_no_record_note_is_limited_to_days_that_meet_the_condition(make_frames, weather_row):
    # 첫날에 적설 기록이 있으므로 "요청 기간에 기록이 없다"고 말하면 틀린다
    weather = [
        weather_row("2024-07-01", {SNOW: "5", TEMP: "-5"}),
        weather_row("2024-07-02", {TEMP: "10"}),
        weather_row("2024-07-03", {TEMP: ""}),  # 조건을 판단하지 못한 날
    ]
    frames = make_frames([], weather_rows=weather)
    args = {"metric": "적설", "end_date": "2024-07-03", "condition_metric": "평균기온"}
    warm = _call(frames, **args, operator=">", threshold=0)
    assert warm.values == () and "조건을 만족한 날에는 적설 기록이 없다(빈 날을 영으로 채우지 않았다)" in warm.notes
    assert NOTE_CONDITION_MISSING in warm.notes and not any("요청 기간에" in note for note in warm.notes)
    none = _call(frames, **args, operator=">", threshold=100)
    assert NOTE_NO_MATCH in none.notes and not any("기록이 없다" in note for note in none.notes)
    cold = _call(frames, **args, operator="<", threshold=0)
    assert [v.value for v in cold.values] == [5.0]


def test_no_day_satisfies_the_condition(frames):
    result = _call(frames, metric="발전량", facility_ids=ONE, condition_metric="일사량", operator=">", threshold=100)
    assert result.values == () and result.coverage == "none" and NOTE_NO_MATCH in result.notes
    assert result.usage.used_facilities == ()


def test_condition_days_without_rows_count_as_missing(frames):
    moved = _call(
        frames,
        metric="발전량",
        facility_ids=ONE,
        end_date="2024-07-07",
        condition_metric="일사량",
        operator=">=",
        threshold=0,
    )
    assert _excluded(moved) == [("condition_missing", 3)]  # 빈 값 1일 + 행 없는 2일


def test_condition_helpers(frames):
    assert condition_from({"metric": "발전량"}) is None
    condition = condition_from({"condition_metric": "일사량", "operator": "<=", "threshold": 3})
    assert condition == Condition(m.METRICS["일사량"], "<=", 3.0) and condition.expression == f"{IRR} <= 3"
    window = Period(date(2024, 7, 1), date(2024, 7, 5))
    found = condition_days(frames, Condition(m.METRICS["SMP"], ">", 102), window)
    assert (sorted(found.matched), found.judged, found.missing) == (["2024-07-03", "2024-07-04"], 4, 1)


# ── 판정기·notes 규칙 ─────────────────────────────────────────────────────


def _judge(frames, **args):
    return judge([CallRecord("get_daily_ranking", args, registry.call("get_daily_ranking", args, frames))], frames)


def test_judge_condition_metric_beyond_its_availability_is_not_a_reason(frames):
    # 조건 지표의 기간 규칙 결측이 일부면 status에 영향이 없다(B2, 조건부 근거 합의 v0.5). 일수는 outside_span으로 알린다
    base = {"metric": "발전량", "start_date": "2024-07-01", "facility_ids": ONE}
    whole = _judge(frames, **base, end_date="2024-07-04", condition_metric="일사량", operator=">=", threshold=0)
    assert (whole.status, whole.caveats) == ("answered", ())
    args = {**base, "end_date": "2024-07-05", "condition_metric": "일사량", "operator": ">=", "threshold": 0}
    beyond = _judge(frames, **args)
    assert (beyond.status, beyond.calls[0].reasons) == ("answered", ())
    counts = _call(frames, **args).usage.to_dict()["day_counts"]
    assert (counts["unknown"]["value"], counts["outside_span"]["value"]) == (1, 1)
    assert _judge(frames, **base, end_date="2024-07-05").status == "answered"  # 조건이 없으면 같은 기간이 충분하다


def test_judge_irradiance_condition_before_observation_start_adds_the_caveat(frames):
    judged = _judge(
        frames,
        metric="발전량",
        start_date="2024-01-01",
        end_date="2024-07-04",
        facility_ids=ONE,
        condition_metric="일사량",
        operator=">=",
        threshold=0,
    )
    assert "NO_IRRADIANCE_BEFORE_2024_03" in judged.caveats


def test_judge_weather_ranking_after_data_end_is_refused_with_the_caveat(frames):
    judged = _judge(frames, metric="평균기온", start_date="2026-01-01", end_date="2026-03-31")
    assert judged.status == "refused" and "NO_WEATHER_2026" in judged.caveats


def test_single_day_condition_not_met_is_answered_not_a_missing_row_and_unjudged_days_say_no_match(frames):
    # 07-03은 행이 있지만 일사 8이라 조건(≥ 10) 불성립 → "확인한 날 중 없다"로 answered(B3), 행 누락이 아니다
    sunny = {"metric": "발전량", "facility_ids": ONE, "condition_metric": "일사량", "operator": ">=", "threshold": 10}
    unmet = _judge(frames, **sunny, start_date="2024-07-03", end_date="2024-07-03")
    assert (unmet.status, unmet.calls[0].reasons, unmet.caveats) == ("answered", (), ())
    outside = _call(frames, **sunny, start_date="2020-01-01", end_date="2020-01-31")  # 조건을 판단한 날이 없다
    assert NOTE_NO_MATCH not in outside.notes


@pytest.mark.parametrize(
    "args",
    [
        {"metric": "발전량", "condition_metric": "일사량", "operator": ">=", "threshold": 10},
        {"metric": "이용률", "order": "bottom"},
        {"metric": "추정정산액", "end_date": "2024-07-07"},
        {"metric": "kwh_per_mj", "condition_metric": "SMP", "operator": ">", "threshold": 100},
        {"metric": "kwh_per_kw_mj", "n": 2},
        {
            "metric": "평균기온",
            "end_date": "2024-07-07",
            "condition_metric": "일사량",
            "operator": "<",
            "threshold": 11,
        },
        {"metric": "적설"},
    ],
)
def test_notes_have_no_digits_and_result_is_json(frames, args):
    result = _call(frames, **args)
    assert not any(ch.isdigit() for note in result.notes for ch in note)
    json.dumps(result.to_dict())


# ── 실제 데이터 ───────────────────────────────────────────────────────────


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_real_data_days_match_period_tools_and_keep_days_with_missing_facility_rows():
    """하루 값 = 같은 하루를 기간으로 부른 기간 도구 값 = 기존 일별 합. 설비 행이 빠진 날도 순위에 들고(주최 측 회신
    2026-10-29), 그 행의 `missing_facilities`는 그날 데이터 기간 안인데 01 행이 없는 설비와 같다."""
    from watt_data.query.calculations import daily_generation
    from watt_data.query.frames import load_frames

    frames = load_frames()
    present: dict[str, set[str]] = {}
    for row in frames.generation:
        present.setdefault(row["일자"], set()).add(row["설비ID"])
    periods = frames.facility_periods

    def absent(day: str) -> set[str]:
        return {f for f, (a, b) in periods.items() if a.isoformat() <= day <= b.isoformat()} - present.get(day, set())

    for order in ("top", "bottom"):
        ranked = _call(frames, metric="발전량", order=order, n=31, start_date="2023-11", end_date="2026-08")
        assert all(set(v.missing_facilities) == absent(v.label) for v in ranked.values)
        legacy = daily_generation(list(frames.generation)).value
        assert all(v.value == pytest.approx(legacy[v.label], rel=1e-12) for v in ranked.values)

    period = {"start_date": "2024-01", "end_date": "2024-12"}
    lowest = _call(frames, metric="발전량", order="bottom", n=10, **period)  # 설비 행이 빠진 날이 하위 날에 든다
    assert any(v.missing_facilities for v in lowest.values) and all(
        absent(v.label) == set(v.missing_facilities) for v in lowest.values
    )
    cases = [
        ("발전량", "get_generation", {}, "기간 합계"),
        ("추정정산액", "get_settlement", {}, "기간 합계"),
        ("이용률", "get_capacity_factor", {"metric": "이용률"}, "기간 평균 이용률"),
        ("kwh_per_mj", "get_capacity_factor", {"metric": "kwh_per_mj"}, "기간 kwh_per_mj"),
        ("kwh_per_kw_mj", "get_capacity_factor", {"metric": "kwh_per_kw_mj"}, "기간 kwh_per_kw_mj"),
    ]
    for metric, tool, extra, label in cases:
        for order in ("top", "bottom"):
            for row in _call(frames, metric=metric, order=order, n=5, **period).values:
                single = registry.call(tool, {"start_date": row.label, "end_date": row.label, **extra}, frames)
                assert row.value == pytest.approx(next(v for v in single.values if v.label == label).value, rel=1e-12)

    hottest = _call(frames, metric="최고기온", n=1, **period).values[0]
    weather = registry.call("get_weather", {"metric": "최고기온", "aggregation": "max", **period}, frames).values[0]
    assert (hottest.value, hottest.period_start) == (weather.value, weather.period_start)
    priciest = _call(frames, metric="SMP", n=1, **period).values[0]
    smp = registry.call("get_smp", {"kind": "주간평균", **period}, frames)
    top = next(v for v in smp.values if v.label == "최고일")
    assert (priciest.value, priciest.period_start) == (top.value, top.period_start)
