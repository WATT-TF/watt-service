"""tools/refuse.py `refuse`: 사유별 반환, 코드가 만든 대안(데이터 기간·지표 표), 숫자 없음 (합성 + 실제 데이터)."""

from __future__ import annotations

import re
from datetime import date

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import metrics, registry
from watt_data.query.common import ToolError, ToolResult
from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START


@pytest.fixture
def frames(make_frames, gen_row):
    rows = [
        gen_row("XA-PV01", "2024-02-10", "5"),
        gen_row("XA-PV01", "2025-03-04", "5"),
        gen_row("XA-PV02", "2025-11-20", "7"),  # 마지막 날: 설비별 끝이 달라도 전체 최댓값을 쓴다
        gen_row("XB-PV01", "2024-09-01", "9"),
    ]
    return make_frames(rows)


def _call(frames, **args):
    result = registry.call("refuse", args, frames)
    assert isinstance(result, ToolResult), result
    return result


@pytest.mark.parametrize("reason", metrics.REFUSE_REASONS)
def test_each_reason_returns_no_numbers_and_coverage_none(frames, reason):
    result = _call(frames, reason=reason, requested="요청 요약")
    assert result.tool == "refuse" and result.coverage == "none"
    assert result.values == () and result.diagnostics == () and result.evidence == () and result.facilities == ()
    assert result.members is None
    assert result.refusal.reason == reason
    assert result.refusal.requested == "요청 요약"


def test_alternatives_come_from_data_period_and_metric_table(frames):
    refusal = _call(frames, reason="period_out_of_range").refusal
    assert (refusal.period_start, refusal.period_end) == (date(2024, 2, 10), date(2025, 11, 20))
    assert refusal.items == tuple(metrics.names(metrics.OUTPUT_METRICS))
    # 조건 전용 지표(06 단위가 없어 수치로 낼 수 없는 것)는 조회 가능한 지표로 안내하지 않는다
    assert not set(refusal.items) & {m.name for m in metrics.WEATHER_CONDITION_ONLY}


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


def test_no_generation_rows_gives_no_period(make_frames):
    refusal = _call(make_frames([]), reason="period_out_of_range").refusal
    assert refusal.period_start is None and refusal.period_end is None
    assert refusal.to_dict()["period_start"] is None


def test_to_dict_is_json_ready(frames):
    out = _call(frames, reason="item_not_in_data", requested="x").to_dict()
    assert out["refusal"] == {
        "reason": "item_not_in_data",
        "requested": "x",
        "period_start": "2024-02-10",
        "period_end": "2025-11-20",
        "items": metrics.names(metrics.OUTPUT_METRICS),
    }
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
def test_real_data_period_equals_supported_range():
    """대안 기간은 데이터에서 계산하지만 공통 지원 범위(상수)와 같아야 한다."""
    from watt_data.query.frames import load_frames

    refusal = _call(load_frames(), reason="period_out_of_range").refusal
    assert (refusal.period_start, refusal.period_end) == (SUPPORTED_START, SUPPORTED_END)
