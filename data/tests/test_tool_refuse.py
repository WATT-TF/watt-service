"""tools/refuse.py `refuse`: 사유별 반환, 코드가 만든 대안(데이터 기간·지표별 기간), 숫자 없음 (합성 + 실제 데이터)."""

from __future__ import annotations

import re
from datetime import date

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import metrics, registry
from watt_data.query.common import ToolError, ToolResult
from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START

D = date.fromisoformat
FIRST, LAST = "2024-02-10", "2025-11-20"


@pytest.fixture
def frames(make_frames, gen_row, weather_row, smp_row):
    generation = [
        gen_row("XA-PV01", FIRST, "5"),
        gen_row("XA-PV01", "2025-03-04", "5"),
        gen_row("XA-PV02", LAST, "7"),  # 제공 기간 끝: 설비별 끝이 달라도 전체 최댓값
        gen_row("XB-PV01", "2024-09-01", "9"),
    ]
    weather = [
        weather_row("2024-01-01", {"평균기온_C": "1.0"}),  # 제공 기간 밖이라 잘린다
        weather_row("2024-03-01", {"평균기온_C": "5.0", "일사합_MJm2": ""}),  # 일사 빈 값은 값 없음
        weather_row("2025-06-30", {"평균기온_C": "25.0", "일사합_MJm2": "20.5"}),
        weather_row("2025-12-31", {"평균기온_C": "0.5", "일사합_MJm2": "5.0"}),  # 제공 기간 밖
    ]
    smp = [
        smp_row(FIRST, {"SMP_주간평균_07to18": "100"}),
        smp_row("2025-10-01", {"SMP_주간평균_07to18": "120"}),  # 이날은 발전량 행이 없다
        smp_row("2025-12-01", {"SMP_주간평균_07to18": "130"}),  # 제공 기간 밖
    ]
    return make_frames(generation, smp, weather)


def _call(frames, **args):
    result = registry.call("refuse", args, frames)
    assert isinstance(result, ToolResult), result
    return result


def _spans(refusal):
    return {item.name: (str(item.start), str(item.end)) for item in refusal.items}


@pytest.mark.parametrize("reason", metrics.REFUSE_REASONS)
def test_each_reason_returns_no_numbers_and_coverage_none(frames, reason):
    result = _call(frames, reason=reason, requested="요청 요약")
    assert result.tool == "refuse" and result.coverage == "none"
    assert result.values == () and result.diagnostics == () and result.evidence == () and result.facilities == ()
    assert result.members is None
    assert result.refusal.reason == reason
    assert result.refusal.requested == "요청 요약"


def test_provided_period_comes_from_generation_data(frames):
    refusal = _call(frames, reason="period_out_of_range").refusal
    assert (refusal.period_start, refusal.period_end) == (D(FIRST), D(LAST))


def test_each_item_carries_its_own_period_inside_provided_period(frames):
    """지표마다 값이 있는 기간만 안내한다. 값이 없는 지표는 빼고, 제공 기간 밖 값은 자른다."""
    assert _spans(_call(frames, reason="item_not_in_data").refusal) == {
        "발전량": (FIRST, LAST),
        "이용률": (FIRST, LAST),
        "추정정산액": (FIRST, FIRST),  # 발전량과 SMP가 모두 있는 날만
        "일사량": ("2025-06-30", "2025-06-30"),
        "평균기온": ("2024-03-01", "2025-06-30"),
        # 적설은 빈 날이 "기록 없음"이라 값이 없어도 기상 행이 있는 날이 조회 가능 기간이다
        "적설": ("2024-03-01", "2025-06-30"),
        "SMP": (FIRST, "2025-10-01"),
    }


def test_items_are_output_metrics_only(frames):
    names = [item.name for item in _call(frames, reason="item_not_in_data").refusal.items]
    output = metrics.names(metrics.OUTPUT_METRICS)
    assert names == [n for n in output if n in names]  # 지표 표 순서
    assert set(names) <= set(output)


def test_usage_is_empty_so_no_caveat_material(frames):
    usage = _call(frames, reason="item_not_in_data").usage
    assert (usage.facilities, usage.start, usage.end, usage.metrics) == ((), None, None, ())
    assert usage.weather_requested is False and usage.irradiance_requested is False
    assert usage.zero_days == usage.missing_days == usage.unit_corrected_rows == 0


@pytest.mark.parametrize("reason", metrics.REFUSE_REASONS)
def test_notes_have_no_digits(frames, reason):
    notes = _call(frames, reason=reason, requested="2026년 9월 1일 10건").notes
    assert notes and not any(re.search(r"\d", note) for note in notes)


def test_requested_is_optional_and_blank_becomes_none(frames):
    assert _call(frames, reason="item_not_in_data").refusal.requested is None
    assert _call(frames, reason="item_not_in_data", requested="  ").refusal.requested is None
    assert _call(frames, reason="item_not_in_data", requested="  패널 고장  ").refusal.requested == "패널 고장"


def test_no_generation_rows_gives_no_period_and_no_items(make_frames, smp_row):
    refusal = _call(
        make_frames([], [smp_row(FIRST, {"SMP_주간평균_07to18": "100"})]), reason="item_not_in_data"
    ).refusal
    assert refusal.period_start is None and refusal.period_end is None and refusal.items == ()
    assert refusal.to_dict()["period_start"] is None


def test_to_dict_is_json_ready(frames):
    out = _call(frames, reason="item_not_in_data", requested="x").to_dict()
    refusal = out["refusal"]
    assert (refusal["reason"], refusal["requested"]) == ("item_not_in_data", "x")
    assert (refusal["period_start"], refusal["period_end"]) == (FIRST, LAST)
    assert refusal["items"][0] == {"name": "발전량", "start": FIRST, "end": LAST}
    assert out["values"] == [] and out["evidence"] == []


def test_bad_reason_or_extra_argument_is_an_input_error(frames):
    bad_reason = registry.call("refuse", {"reason": "unknown"}, frames)
    assert isinstance(bad_reason, ToolError) and bad_reason.code == "bad_arguments"
    missing = registry.call("refuse", {}, frames)
    assert isinstance(missing, ToolError) and missing.code == "bad_arguments"
    extra = registry.call("refuse", {"reason": "item_not_in_data", "start_date": "2024-01-01"}, frames)
    assert isinstance(extra, ToolError) and extra.code == "bad_arguments"


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_real_data_periods_match_data_dictionary():
    """제공 기간은 공통 지원 범위와 같고, 기상은 2025년까지, 일사는 관측 시작일부터다(데이터사전)."""
    from watt_data.query.frames import load_frames

    refusal = _call(load_frames(), reason="period_out_of_range").refusal
    assert (refusal.period_start, refusal.period_end) == (SUPPORTED_START, SUPPORTED_END)
    spans = {item.name: (item.start, item.end) for item in refusal.items}
    assert set(spans) == set(metrics.names(metrics.OUTPUT_METRICS))
    full = (SUPPORTED_START, SUPPORTED_END)
    assert spans["발전량"] == spans["이용률"] == spans["추정정산액"] == spans["SMP"] == full
    assert spans["일사량"] == (D("2024-03-07"), D("2025-12-31"))
    weather = [x.name for x in metrics.WEATHER_OUTPUT_METRICS if x.name != "일사량"]
    assert all(spans[name] == (SUPPORTED_START, D("2025-12-31")) for name in weather)
