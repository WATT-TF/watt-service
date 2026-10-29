"""query.judgement `judge`: DEC-20261028-04 합성 테스트 1~14번 + 계약 v2.2 경계 (합성 데이터 + 실제 데이터).

합성 데이터만 쓴다(공개 질문 원문·ID·정답값 없음). 기간 안 행 누락이 ZERO_OR_MISSING_DAYS로 섞이지 않게
대부분 하루 단위로 요청한다.
"""

from __future__ import annotations

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import metrics as m
from watt_data.query import registry
from watt_data.query.common import ToolError, ToolResult, Usage, ValueRow
from watt_data.query.judgement import CallRecord, judge

WIND = next(x for x in m.WEATHER_OUTPUT_METRICS if x.unit == "m/s")
IRR, TEMP, SNOW = "일사합_MJm2", "평균기온_C", "적설최대_cm"
SMP_COL = "SMP_주간평균_07to18"


@pytest.fixture
def frames(make_frames, gen_row, weather_row, smp_row):
    generation = [
        # XA-PV01: 지원 범위 전체(짧은 이력 아님)
        gen_row("XA-PV01", "2023-11-01", "5"),
        gen_row("XA-PV01", "2024-05-01", "5"),
        gen_row("XA-PV01", "2024-06-01", "0"),  # 기록된 0
        gen_row("XA-PV01", "2024-07-01", "4", capacity=""),  # 용량 결측
        gen_row("XA-PV01", "2025-03-01", "0", flag="Y(÷1000)"),  # 보정 구간의 0 행
        gen_row("XA-PV01", "2026-05-01", "6"),
        gen_row("XA-PV01", "2026-08-31", "6"),
        # XA-PV02: 2026-04부터(짧은 이력)
        gen_row("XA-PV02", "2026-04-01", "3"),
        gen_row("XA-PV02", "2026-05-01", "3"),
        gen_row("XA-PV02", "2026-08-31", "3"),
        # XB-PV01: 지원 범위 전체, 2024-05-03 행 없음
        gen_row("XB-PV01", "2023-11-01", "7"),
        gen_row("XB-PV01", "2024-05-01", "7"),
        gen_row("XB-PV01", "2025-03-02", "5"),  # 보정 구간 날짜지만 단위보정 열이 N(열로 판정하는지 확인)
        gen_row("XB-PV01", "2026-08-31", "7"),
    ]
    weather = [
        weather_row("2023-11-01", {TEMP: "10", WIND.column: "2"}),
        weather_row("2023-12-01", {TEMP: "3", SNOW: "2"}),  # 일사 없음(관측 시작 전)
        weather_row("2024-03-07", {TEMP: "8", IRR: "12"}),
        weather_row("2024-03-20", {TEMP: "9", IRR: "13"}),
        weather_row("2024-05-01", {TEMP: "18", IRR: "15", WIND.column: "3"}),
        weather_row("2024-05-02", {TEMP: "19", IRR: ""}),  # 일사 부분 결측(날짜 단위)
        weather_row("2024-07-01", {TEMP: "25", IRR: "20"}),  # 적설 기록 없음
        weather_row("2025-07-01", {TEMP: "27", IRR: "18", WIND.column: "2.5"}),
        weather_row("2025-12-31", {TEMP: "1", IRR: "5", WIND.column: "4"}),  # 기상 마지막 날
    ]
    smp = [smp_row(d, {SMP_COL: p}) for d, p in (("2023-11-01", "100"), ("2024-05-01", "120"), ("2026-08-31", "90"))]
    return make_frames(generation, smp, weather)


def _record(frames, tool, **kwargs):
    extra = {k: kwargs.pop(k) for k in ("named_facilities", "purpose", "install_type_shown") if k in kwargs}
    return CallRecord(tool, kwargs, registry.call(tool, kwargs, frames), **extra)


def _judge(frames, *records):
    return judge(records, frames)


def _gen(frames, facilities, start, end=None, **extra):
    return _record(frames, "get_generation", start_date=start, end_date=end or start, facility_ids=facilities, **extra)


def _weather(frames, metric, start, end=None, how="mean"):
    return _record(frames, "get_weather", metric=metric, aggregation=how, start_date=start, end_date=end or start)


def _status_caveats(result):
    return result.status, result.caveats


# --- DEC-20261028-04 합성 테스트 1~14 ---


def test_01_named_short_history_before_start_is_refused(frames):
    result = _judge(frames, _gen(frames, ["XA-PV02"], "2024-05-01"))
    assert _status_caveats(result) == ("refused", ("SHORT_HISTORY_FACILITY",))
    assert result.calls[0].reasons == ("named_facility_no_data",)


def test_02_named_outside_supported_range_is_out_of_scope(frames):
    result = _judge(frames, _gen(frames, ["XA-PV01"], "2027-01-01", "2027-01-31"))
    assert _status_caveats(result) == ("refused", ("OUT_OF_SCOPE",))
    assert result.calls[0].reasons == ("period_out_of_range",)


def test_03_group_before_short_history_start_is_answered_without_caveat(frames):
    result = _judge(frames, _gen(frames, ["가본부"], "2024-05-01"))
    assert _status_caveats(result) == ("answered", ())


def test_04_group_including_short_history_facility_gets_caveat(frames):
    assert _status_caveats(_judge(frames, _gen(frames, ["가본부"], "2026-05-01"))) == (
        "answered",
        ("SHORT_HISTORY_FACILITY",),
    )


def test_05_day_level_irradiance_gap_is_answered(frames):
    assert _status_caveats(_judge(frames, _weather(frames, "일사량", "2024-05-01", "2024-05-02", "sum"))) == (
        "answered",
        (),
    )


def test_06_no_irradiance_in_whole_period_is_refused(frames):
    result = _judge(frames, _weather(frames, "일사량", "2023-12-01", "2023-12-31", "sum"))
    assert _status_caveats(result) == ("refused", ("NO_IRRADIANCE_BEFORE_2024_03",))
    assert result.calls[0].reasons == ("metric_not_available",)


def test_07_smp_without_generation_has_no_zero_or_missing(frames):
    record = _record(frames, "get_smp", kind="주간평균", start_date="2024-05-01", end_date="2024-05-01")
    assert _status_caveats(_judge(frames, record)) == ("answered", ())


def test_08_recorded_zero_is_a_value_with_zero_or_missing(frames):
    result = _judge(frames, _gen(frames, ["XA-PV01"], "2024-06-01"))
    assert _status_caveats(result) == ("answered", ("ZERO_OR_MISSING_DAYS",))


def test_09_generation_in_2026_has_no_weather_caveat(frames):
    assert _status_caveats(_judge(frames, _gen(frames, ["XA-PV01"], "2026-05-01"))) == ("answered", ())


def test_10_weather_in_2026_is_refused(frames):
    result = _judge(frames, _weather(frames, "평균기온", "2026-05-01", "2026-05-31"))
    assert _status_caveats(result) == ("refused", ("NO_WEATHER_2026",))


def test_11_capacity_missing_blocks_only_per_capacity_efficiency(frames):
    args = {"start_date": "2024-07-01", "end_date": "2024-07-01", "facility_ids": ["XA-PV01"]}
    per_kw = _record(frames, "get_capacity_factor", metric="kwh_per_kw_mj", **args)
    per_mj = _record(frames, "get_capacity_factor", metric="kwh_per_mj", **args)
    assert _judge(frames, per_kw).calls[0].reasons == ("capacity_missing",)
    assert _judge(frames, per_kw).status == "refused"
    assert _status_caveats(_judge(frames, per_mj)) == ("answered", ())


def test_12_estimated_settlement(frames):
    record = _record(frames, "get_settlement", start_date="2024-05-01", end_date="2024-05-01", facility_ids=["XA-PV01"])
    assert _status_caveats(_judge(frames, record)) == ("answered", ("ESTIMATED_SETTLEMENT",))


def test_13_unsupported_item_with_supported_part_is_partial(frames):
    result = _judge(
        frames, _record(frames, "refuse", reason="item_not_in_data"), _gen(frames, ["XA-PV01"], "2024-05-01")
    )
    assert _status_caveats(result) == ("partial", ("OUT_OF_SCOPE",))
    assert [c.outcome for c in result.calls] == ["unanswered", "answered"]


def test_14_wind_value_alone_is_answered_and_2026_is_refused(frames):
    assert _status_caveats(_judge(frames, _weather(frames, WIND.name, "2025-07-01"))) == ("answered", ())
    assert _status_caveats(_judge(frames, _weather(frames, WIND.name, "2026-05-01"))) == (
        "refused",
        ("NO_WEATHER_2026",),
    )


# --- UNIT_CORRECTED_2025H1: 계산에 쓴 행 기준(주최 측 회신 2026-10-29) ---


def test_unit_corrected_needs_a_corrected_row_used(frames):
    # 보정 구간의 0 행을 계산에 썼으면 UNIT_CORRECTED_2025H1과 ZERO_OR_MISSING_DAYS를 함께 넣는다
    assert _status_caveats(_judge(frames, _gen(frames, ["XA-PV01"], "2025-03-01"))) == (
        "answered",
        ("UNIT_CORRECTED_2025H1", "ZERO_OR_MISSING_DAYS"),
    )
    # 날짜가 보정 구간이어도 계산에 쓴 행의 단위보정 열이 Y가 아니면 넣지 않는다(날짜가 아니라 열로 판정)
    assert _status_caveats(_judge(frames, _gen(frames, ["XB-PV01"], "2025-03-02"))) == ("answered", ())


def test_refusal_in_correction_period_has_no_unit_corrected(frames):
    # 데이터 시작 전 설비를 지명해 수치 없이 거절하면 쓴 행이 없다 → 거절 사유 코드만
    result = _judge(frames, _gen(frames, ["XA-PV02"], "2025-01-01", "2025-06-30"))
    assert _status_caveats(result) == ("refused", ("SHORT_HISTORY_FACILITY",))


# --- 계약 v2.2 경계 ---


def test_mixed_selection_named_missing_but_group_has_values_is_partial(frames):
    result = _judge(frames, _gen(frames, ["가본부", "XA-PV02"], "2024-05-01"))
    assert _status_caveats(result) == ("partial", ("SHORT_HISTORY_FACILITY",))
    assert result.calls[0].reasons == ("named_facility_no_data",)


def test_named_facilities_override_args(frames):
    # 나안: 계획 단계가 출처를 넘기면 인자(그룹 이름)보다 우선한다
    record = _gen(frames, ["가본부"], "2024-05-01", named_facilities=("XA-PV02",))
    assert _judge(frames, record).status == "partial"


def test_tool_error_leaves_no_status(frames):
    error = _gen(frames, ["없는설비"], "2024-05-01")
    assert isinstance(error.result, ToolError)
    result = _judge(frames, error)
    assert (result.status, result.tool_errors, result.calls[0].outcome) == (None, 1, "tool_error")
    assert result.calls[0].error_code == "unknown_facility" and result.caveats == ()


def test_partial_replacement_keeps_error_and_status_none(frames):
    # 답 조립 단계가 일부만 대신한 재시도라 오류 호출을 남긴 경우
    result = _judge(frames, _gen(frames, ["없는설비"], "2024-05-01"), _gen(frames, ["XA-PV01"], "2024-05-01"))
    assert (result.status, result.tool_errors) == (None, 1)
    assert [c.outcome for c in result.calls] == ["tool_error", "answered"]


def test_retry_success_with_final_calls_only(frames):
    assert _judge(frames, _gen(frames, ["XA-PV01"], "2024-05-01")).status == "answered"


def test_no_calls_has_no_status(frames):
    assert judge((), frames).status is None


def test_period_clipped_is_partial_out_of_scope(frames):
    result = _judge(frames, _gen(frames, ["XA-PV01"], "2026-08-31", "2026-09-30"))
    assert _status_caveats(result) == ("partial", ("OUT_OF_SCOPE",))
    assert result.calls[0].reasons == ("period_clipped",)


def test_period_partly_before_irradiance_start_is_partial(frames):
    result = _judge(frames, _weather(frames, "일사량", "2024-03-01", "2024-03-31", "sum"))
    assert _status_caveats(result) == ("partial", ("NO_IRRADIANCE_BEFORE_2024_03",))


def test_exact_date_without_row_is_refused_with_zero_or_missing(frames):
    result = _judge(frames, _gen(frames, ["XB-PV01"], "2024-05-03"))
    assert _status_caveats(result) == ("refused", ("ZERO_OR_MISSING_DAYS",))
    assert result.calls[0].reasons == ("exact_date_no_row",)


def test_month_string_is_not_an_exact_date(frames):
    record = _gen(frames, ["XB-PV01"], "2024-04", "2024-04")  # 한 달: 정확한 날짜 요청이 아니다
    assert _judge(frames, record).calls[0].reasons == ("no_valid_values",)


def test_snow_without_record_is_answered(frames):
    assert _status_caveats(_judge(frames, _weather(frames, "적설", "2024-07-01", how="max"))) == ("answered", ())
    assert _judge(frames, _weather(frames, "적설", "2026-05-01", how="max")).status == "refused"


def test_list_facilities_info_and_install_type_shown(frames):
    default = _judge(frames, _record(frames, "list_facilities"))  # 전체 목록(짧은 이력 XA-PV02 포함)
    assert _status_caveats(default) == ("answered", ("SHORT_HISTORY_FACILITY", "CAPACITY_FACTOR_SIMPLE"))
    hidden = _judge(frames, _record(frames, "list_facilities", install_type_shown=False))
    assert _status_caveats(hidden) == ("answered", ("SHORT_HISTORY_FACILITY",))


def _manual(tool, values=(), facilities=(), used=(), metrics=(m.FACILITY_METRICS[0].name,), unit_rows=0):
    usage = Usage((), None, None, metrics, unit_corrected_rows=unit_rows, used_facilities=used)
    return ToolResult(tool, tuple(values), (), usage, "full" if values else "none", None, facilities=facilities)


def test_list_facilities_without_info_is_unanswered(frames):
    record = CallRecord("list_facilities", {}, _manual("list_facilities", metrics=()))
    assert _status_caveats(_judge(frames, record)) == ("refused", ())


def test_unset_used_facilities_is_an_error(frames):
    result = _manual("get_generation", [ValueRow("기간 합계", 1.0, "kWh", "f")], used=None)
    with pytest.raises(ValueError, match="used_facilities"):
        judge((CallRecord("get_generation", {"start_date": "2024-05-01", "end_date": "2024-05-01"}, result),), frames)


def _monthly(frames, labels, purpose=None):
    rows = [ValueRow(label, 0.0 if label == "2025-02" else 10.0, "kWh", "f") for label in labels]
    rows.append(ValueRow("최고 월", 10.0, "kWh", "f"))  # 극값 요약 행은 월 라벨이 아니다
    args = {"metric": "발전량", "start_date": "2025-01", "end_date": "2025-03"}
    result = _manual("get_monthly_series", rows, used=("XA-PV01",), unit_rows=3)  # 보정 행을 계산에 씀
    return CallRecord("get_monthly_series", args, result, purpose=purpose)


@pytest.mark.parametrize("purpose", [None, "series"])
def test_monthly_missing_month_is_partial_for_series(frames, purpose):
    result = _judge(frames, _monthly(frames, ["2025-01", "2025-03"], purpose))
    assert result.status == "partial" and result.calls[0].reasons == ("missing_months",)


def test_monthly_missing_month_is_answered_for_extrema_only(frames):
    assert _judge(frames, _monthly(frames, ["2025-01", "2025-03"], "extrema_only")).status == "answered"


def test_monthly_zero_value_month_is_kept_as_answered(frames):
    result = _judge(frames, _monthly(frames, ["2025-01", "2025-02", "2025-03"]))
    assert _status_caveats(result) == ("answered", ("UNIT_CORRECTED_2025H1",))


def test_caveats_follow_06_enum_order_and_dict_shape(frames):
    result = _judge(frames, _weather(frames, "평균기온", "2026-05-01"), _gen(frames, ["가본부"], "2026-05-01"))
    assert result.caveats == ("NO_WEATHER_2026", "SHORT_HISTORY_FACILITY")
    out = result.to_dict()
    assert list(out) == ["status", "caveats", "calls", "tool_errors"]
    assert list(out["calls"][0]) == ["index", "tool", "outcome", "reasons", "caveats", "error_code"]


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_contract_examples_on_real_data():
    """계약 9절 예시 1·2·3(합성 질문, 실제 데이터)."""
    from watt_data.query.frames import load_frames

    frames = load_frames()
    group = _gen(frames, ["보령발전본부"], "2024-06-01", "2024-06-30")
    named = _gen(frames, ["BR-PV06"], "2025-01-01", "2025-12-31")
    mixed = _gen(frames, ["보령발전본부", "BR-PV07"], "2025-03-01", "2025-03-31")
    assert _status_caveats(judge((group,), frames)) == ("answered", ())
    # 수치 없이 거절하면 계산에 쓴 행이 없어 UNIT_CORRECTED_2025H1은 넣지 않는다(주최 측 회신 2026-10-29)
    assert _status_caveats(judge((named,), frames)) == ("refused", ("SHORT_HISTORY_FACILITY",))
    assert _status_caveats(judge((mixed,), frames)) == ("partial", ("UNIT_CORRECTED_2025H1", "SHORT_HISTORY_FACILITY"))


@pytest.mark.parametrize("dash", ["\u2010", "\u2011", "\u2013", "\u2212", "\uff0d"])
def test_dash_characters_in_period_judge_like_ascii(frames, dash):
    """판정기는 LLM이 낸 원래 인자로 기간을 다시 해석한다. 하이픈 모양 문자도 ASCII와 같은 판정이어야 한다(WATT-103)."""
    ascii_result = _judge(frames, _gen(frames, ["XA-PV01"], "2023-10-01", "2023-11-30"))
    result = _judge(frames, _gen(frames, ["XA-PV01"], f"2023{dash}10{dash}01", f"2023{dash}11{dash}30"))
    assert _status_caveats(result) == _status_caveats(ascii_result)
    assert result.calls[0].reasons == ascii_result.calls[0].reasons
    assert "period_clipped" in result.calls[0].reasons and "OUT_OF_SCOPE" in result.caveats
