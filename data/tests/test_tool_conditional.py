"""tools/conditional.py `get_conditional_summary`: 조건 만족 일수·결측 제외·만족일 없음·집계 규칙·판정기 (합성 + 실제 데이터).

합성 데이터만 쓴다(공개 질문 원문·ID·정답값 없음). 설비는 conftest의 XA-PV01·XA-PV02·XB-PV01이다.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import registry
from watt_data.query.common import ToolError, ToolResult
from watt_data.query.condition import NOTE_CONDITION_MISSING, NOTE_NO_MATCH
from watt_data.query.judgement import CallRecord, judge
from watt_data.query.tools.conditional import LABEL_JUDGED, LABEL_MATCHED, NOTE_TIE
from watt_data.query.tools.daily_notes import NOTE_PARTIAL_DAY
from watt_data.query.tools.settlement import NOTE_SMP_MISSING

IRR, TEMP, SNOW, RAIN = "일사합_MJm2", "평균기온_C", "적설최대_cm", "강수량_mm"
SMP_COL = "SMP_주간평균_07to18"
BOTH = ["XA-PV01", "XB-PV01"]
WARM = {"condition_metric": "평균기온", "operator": ">=", "threshold": 20}


def _call(frames, **args):
    args = {"start_date": "2024-07-01", "end_date": "2024-07-05", **WARM, **args}
    result = registry.call("get_conditional_summary", args, frames)
    assert isinstance(result, ToolResult), result
    return result


def _value(result):
    return result.values[0]


def _counts(result):
    by_label = {v.label: v.value for v in result.values}
    return by_label[LABEL_MATCHED], by_label[LABEL_JUDGED]


def _excluded(result):
    return [(e.reason, e.days) for e in result.usage.excluded_days]


def _row(facility_id, day, kwh, util="0.1", flag="N"):
    return f"{facility_id},이름,본부,지상형,{day},100,{kwh},{util},{flag},{kwh},"


@pytest.fixture
def frames(make_frames, weather_row, smp_row):
    """07-01~05. 기온 25·25·10·25·빈 값 → 만족 01·02·04, 판단 못 함 05. XB-PV01은 07-02 행이 없다."""
    gen = [_row("XA-PV01", f"2024-07-0{d}", kwh, util) for d, kwh, util in
           (("1", "10", "0.1"), ("2", "20", "0.5"), ("3", "99", "0.9"), ("4", "0", "0.3"), ("5", "7", "0.1"))]  # fmt: skip
    gen += [_row("XB-PV01", f"2024-07-0{d}", kwh, "0.3") for d, kwh in (("1", "5"), ("3", "5"), ("4", "8"), ("5", "1"))]
    gen += [_row(f, day, "1") for f in BOTH for day in ("2023-11-01", "2026-08-31")]  # 짧은 이력 설비가 아니게
    temps = {"1": "25", "2": "25", "3": "10", "4": "25", "5": ""}
    weather = [
        weather_row(f"2024-07-0{d}", {TEMP: t, IRR: "10", SNOW: "3" if d == "3" else ""}) for d, t in temps.items()
    ]
    smp = [smp_row(f"2024-07-0{d}", {SMP_COL: p}) for d, p in (("1", "100"), ("2", "200"), ("4", "50"))]
    return make_frames(gen, smp, weather)


def test_counts_matched_and_judged_days_and_leaves_out_unknown_days(frames):
    result = _call(frames, target_metric="발전량", aggregation="sum", facility_ids=BOTH)
    assert _counts(result) == (3.0, 4.0)  # 만족 01·02·04, 판단한 날 01~04
    assert _excluded(result) == [("condition_missing", 1)] and NOTE_CONDITION_MISSING in result.notes
    assert result.coverage == "partial" and result.usage.metrics == ("발전량", "평균기온")
    counted = next(v for v in result.values if v.label == LABEL_MATCHED)
    assert (counted.unit, counted.period_start, counted.period_end) == ("일", date(2024, 7, 1), date(2024, 7, 5))


def test_generation_sum_and_daily_mean_keep_days_with_a_missing_facility(frames):
    # 01: 10+5, 02: 20(XB-PV01 행 없음, 있는 행만), 04: 0+8 → 합 43, 일 평균 43/3
    total = _call(frames, target_metric="발전량", aggregation="sum", facility_ids=BOTH)
    mean = _call(frames, target_metric="발전량", aggregation="mean", facility_ids=BOTH)
    assert (_value(total).label, _value(total).value, _value(total).observed_days) == ("합계", 43.0, 3)
    assert _value(mean).value == pytest.approx(43 / 3)  # 설비-일 행 평균(43/5)이 아니다
    assert total.usage.missing_days == 1 and total.usage.zero_days == 1  # 행 없는 설비-일, 영 행
    assert _value(total).formula == "sum(sum(발전량_kWh) by 일자) where 평균기온_C >= 20"


def test_generation_extremes_keep_days_with_a_missing_facility_like_the_ranking(frames):
    # 주최 측 회신(2026-10-29): 행이 없는 설비가 있는 날도 있는 행만 더해 비교한다(합계·평균과 같은 하루 값)
    low = _call(frames, target_metric="발전량", aggregation="min", facility_ids=BOTH)
    assert (_value(low).label, _value(low).value, _value(low).period_start) == ("최솟값", 8.0, date(2024, 7, 4))
    assert _value(low).missing_facilities == ()
    high = _call(frames, target_metric="발전량", aggregation="max", facility_ids=BOTH)
    # 07-02는 XB-PV01 행이 없지만 XA-PV01 20으로 최댓값이다. 고른 날의 행이 없는 설비를 값 행에 남긴다
    assert (_value(high).value, _value(high).period_start) == (20.0, date(2024, 7, 2))
    assert _value(high).missing_facilities == ("XB-PV01",) and NOTE_PARTIAL_DAY in high.notes
    assert _excluded(high) == [("condition_missing", 1)] and high.usage.missing_days == 1
    assert _value(high).observed_days == 3


def test_extremes_count_caveat_inputs_over_every_matched_day(frames):
    # 최고·최저는 만족한 날을 모두 계산해 고른다 → 영 행·누락·기여 설비는 고른 날이 아니라 만족한 날 전체 기준(보완 8)
    high = _call(frames, target_metric="발전량", aggregation="max", facility_ids=BOTH)
    assert _value(high).period_start == date(2024, 7, 2)  # 고른 날에는 영 행도, XB-PV01 행도 없다
    assert (high.usage.zero_days, high.usage.missing_days) == (1, 1)  # 07-04 XA-PV01 영 행, 07-02 XB-PV01 행 없음
    assert high.usage.used_facilities == ("XA-PV01", "XB-PV01")  # XB-PV01은 07-01·04 계산에 썼다


def test_value_rows_point_at_their_evidence_lines(frames):
    """집계 값은 대상 근거(0번), 일수 두 행은 조건 근거 두 줄(만족일, 값 있는 날)을 가리킨다."""
    result = _call(frames, target_metric="추정정산액", aggregation="sum", facility_ids=BOTH)
    by_label = {v.label: v.evidence for v in result.values}
    assert by_label == {"합계": 0, LABEL_MATCHED: 2, LABEL_JUDGED: 3}  # 근거: 01, 03(SMP), 조건 만족일, 조건 값
    assert [e.source_file for e in result.evidence][:2] == [
        "01_보령태양광_발전량_일별.csv",
        "03_SMP_육지_일별집계_시간별포함.csv",
    ]


def test_extreme_tie_takes_the_earliest_day(frames):
    result = _call(frames, target_metric="일사량", aggregation="max")
    assert (_value(result).value, _value(result).period_start) == (10.0, date(2024, 7, 1)) and NOTE_TIE in result.notes


def test_utilization_mean_is_the_row_mean_and_sum_is_rejected(frames):
    result = _call(frames, target_metric="이용률", aggregation="mean", facility_ids=BOTH)
    # 행: 0.1·0.3(01), 0.5(02), 0.3·0.3(04) → 30%. 날짜 평균의 평균이면 (20+50+30)/3
    assert _value(result).value == pytest.approx(30.0) and _value(result).unit == "%"
    top = _call(frames, target_metric="이용률", aggregation="max", facility_ids=BOTH)
    assert (_value(top).value, _value(top).period_start) == (pytest.approx(50.0), date(2024, 7, 2))
    args = {
        "target_metric": "이용률",
        "aggregation": "sum",
        "start_date": "2024-07-01",
        "end_date": "2024-07-05",
        **WARM,
    }
    error = registry.call("get_conditional_summary", args, frames)
    assert isinstance(error, ToolError) and error.field == "aggregation" and "sum" not in error.valid


def test_settlement_sum_skips_matched_days_without_smp(frames):
    # 일사 ≥ 10은 다섯 날 모두 만족한다. SMP는 01·02·04에만 있어 03·05는 정산을 만들 수 없다
    sunny = {"condition_metric": "일사량", "operator": ">=", "threshold": 10}
    result = _call(frames, target_metric="추정정산액", aggregation="sum", facility_ids=["XA-PV01"], **sunny)
    assert _value(result).value == 10 * 100 + 20 * 200 + 0 * 50 and _value(result).observed_days == 3
    assert _excluded(result) == [("smp_missing", 2)] and result.coverage == "partial"
    assert NOTE_SMP_MISSING in result.notes
    # 01·03은 만족일(다섯 날)의 행만: 01 다섯 행, 03은 SMP 행이 있는 세 날. 조건 근거 두 줄은 만족 5·값 있음 5
    assert [(e.source_file[:2], e.row_count) for e in result.evidence] == [("01", 5), ("03", 3), ("02", 5), ("02", 5)]


def test_weather_target_ignores_facilities_and_condition_is_in_the_evidence(frames):
    result = _call(frames, target_metric="일사량", aggregation="sum", facility_ids=["XB-PV01"])
    assert _value(result).value == 30.0 and result.members is None and result.usage.used_facilities == ()
    assert (result.usage.weather_requested, result.usage.irradiance_requested) == (True, True)
    target, matched, judged = result.evidence
    period = "2024-07-01<=일자<=2024-07-05"
    assert (target.filter, target.row_count) == (f"{period} and 일자 ∈ 조건 만족일(02 평균기온_C >= 20)", 3)
    assert (matched.filter, matched.columns, matched.row_count) == (f"{period} and 평균기온_C >= 20", ("일자", TEMP), 3)
    assert (judged.filter, judged.row_count) == (f"{period} and 평균기온_C 값 있음", 4)


def test_snow_without_record_on_matched_days_is_none_with_a_limited_note(frames):
    result = _call(frames, target_metric="적설", aggregation="max")  # 적설은 기온 10인 07-03에만 있다
    assert result.values == () and result.coverage == "none"
    assert "조건을 만족한 날에는 적설 기록이 없다(빈 날을 영으로 채우지 않았다)" in result.notes


def test_no_matched_day_is_none(frames):
    result = _call(frames, target_metric="발전량", aggregation="sum", threshold=100)
    assert result.values == () and result.coverage == "none" and NOTE_NO_MATCH in result.notes


def test_no_match_note_only_when_some_day_was_judged(frames):
    # 기간이 지원 범위 밖이거나 조건 값이 모두 없으면 "만족한 날이 없다"고 말할 수 없다
    outside = _call(frames, target_metric="발전량", aggregation="sum", start_date="2020-01-01", end_date="2020-01-31")
    unknown = _call(frames, target_metric="발전량", aggregation="sum", start_date="2026-01-01", end_date="2026-01-31")
    assert NOTE_NO_MATCH not in outside.notes and NOTE_NO_MATCH not in unknown.notes
    assert NOTE_CONDITION_MISSING in unknown.notes


def test_matched_days_without_target_values_are_none(make_frames, weather_row):
    frames = make_frames([], weather_rows=[weather_row("2024-07-01", {TEMP: "25"})])
    result = _call(frames, target_metric="일사량", aggregation="mean", end_date="2024-07-01")
    assert result.values == () and result.coverage == "none"  # 만족 일수만 내지 않는다


def test_missing_condition_argument_is_an_input_error(frames):
    args = {"target_metric": "발전량", "aggregation": "sum", "start_date": "2024-07", "end_date": "2024-07"}
    error = registry.call("get_conditional_summary", {**args, "condition_metric": "평균기온", "operator": ">="}, frames)
    assert isinstance(error, ToolError) and error.code == "bad_arguments"


# ── 판정기·notes 규칙 ─────────────────────────────────────────────────────


def _judge(frames, **args):
    full = {"start_date": "2024-07-01", "end_date": "2024-07-04", **WARM, **args}
    result = registry.call("get_conditional_summary", full, frames)
    return judge([CallRecord("get_conditional_summary", full, result)], frames)


def test_judge_answered_partial_and_refused(frames):
    assert _judge(frames, target_metric="SMP", aggregation="mean").status == "answered"
    # 조건 지표(기온) 제공 기간 밖 하루는 사유가 아니다(B2, 조건부 근거 합의 v0.5). 대상 지표가 벗어나면 사유다(A5)
    b2 = _judge(frames, target_metric="발전량", aggregation="sum", facility_ids=BOTH, end_date="2024-07-05")
    assert (b2.status, b2.calls[0].reasons) == ("answered", ())
    beyond = _judge(frames, target_metric="SMP", aggregation="mean", end_date="2024-07-05")  # SMP 제공 기간 밖 하루
    assert beyond.status == "partial" and beyond.calls[0].reasons == ("metric_not_available",)
    # 조건 값 전체가 기간 규칙 결측(2026년 기상): 값이 없어도 partial(B5, 주최 측 회신 2-②)
    later = _judge(frames, target_metric="발전량", aggregation="sum", start_date="2026-01-01", end_date="2026-03-31")
    assert (later.status, later.calls[0].reasons) == ("partial", ("condition_not_available",))
    assert later.caveats == ("NO_WEATHER_2026",)


def test_judge_single_day_condition_not_met_is_answered_not_a_missing_row(frames):
    # 07-03은 XA-PV01 행이 있지만 기온 10이라 조건 불성립 → "확인한 날 중 없다"로 answered(B3), 행 누락이 아니다
    day = {"start_date": "2024-07-03", "end_date": "2024-07-03", "facility_ids": ["XA-PV01"]}
    unmet = _judge(frames, target_metric="발전량", aggregation="sum", **day)
    assert (unmet.status, unmet.calls[0].reasons, unmet.caveats) == ("answered", (), ())
    # 07-02는 조건을 만족하지만 XB-PV01 행이 없다 → 행 누락
    gap = {"start_date": "2024-07-02", "end_date": "2024-07-02", "facility_ids": ["XB-PV01"]}
    missing = _judge(frames, target_metric="발전량", aggregation="sum", **gap)
    assert missing.calls[0].reasons == ("exact_date_no_row",) and "ZERO_OR_MISSING_DAYS" in missing.caveats


@pytest.mark.parametrize(
    "args",
    [
        {"target_metric": "발전량", "aggregation": "min", "facility_ids": BOTH},
        {"target_metric": "이용률", "aggregation": "mean"},
        {"target_metric": "추정정산액", "aggregation": "mean"},
        {"target_metric": "적설", "aggregation": "sum", "condition_metric": "강수량", "operator": "<", "threshold": 1},
        {"target_metric": "SMP", "aggregation": "max", "end_date": "2024-07-09"},
    ],
)
def test_notes_have_no_digits_and_result_is_json(frames, args):
    result = _call(frames, **args)
    assert not any(ch.isdigit() for note in result.notes for ch in note)
    json.dumps(result.to_dict())


# ── 실제 데이터 ───────────────────────────────────────────────────────────


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_real_data_always_true_condition_matches_the_period_tools():
    """모든 날이 만족하는 조건이면 기간 도구와 같은 값이다(합계·일 평균·이용률·정산·기상 극값)."""
    from watt_data.query.frames import load_frames

    frames = load_frames()
    period = {"start_date": "2024-01", "end_date": "2024-12"}
    always = {"condition_metric": "평균기온", "operator": ">", "threshold": -100}

    def conditional(target, how):
        result = registry.call(
            "get_conditional_summary", {"target_metric": target, "aggregation": how, **always, **period}, frames
        )
        assert _counts(result)[0] == 366  # 2024년 모든 날
        return _value(result)

    def tool(name, label, **extra):
        return next(v for v in registry.call(name, {**period, **extra}, frames).values if v.label == label)

    assert conditional("발전량", "sum").value == pytest.approx(tool("get_generation", "기간 합계").value, rel=1e-12)
    assert conditional("발전량", "mean").value == pytest.approx(tool("get_generation", "일 평균").value, rel=1e-12)
    assert conditional("이용률", "mean").value == pytest.approx(
        tool("get_capacity_factor", "기간 평균 이용률").value, rel=1e-12
    )
    assert conditional("추정정산액", "sum").value == pytest.approx(tool("get_settlement", "기간 합계").value, rel=1e-12)
    for how, label in (("max", "최댓값"), ("min", "최솟값")):
        mine, theirs = conditional("최고기온", how), tool("get_weather", label, metric="최고기온", aggregation=how)
        assert (mine.value, mine.period_start) == (theirs.value, theirs.period_start)
    high = conditional("추정정산액", "max")
    ranked = registry.call("get_daily_ranking", {"metric": "추정정산액", "n": 1, **period}, frames).values[0]
    assert (high.value, high.period_start) == (ranked.value, ranked.period_start)
