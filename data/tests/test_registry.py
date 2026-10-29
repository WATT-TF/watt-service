"""query.registry: 공통 처리(인자 검사·기본값·기간·설비·members)와 오류 객체 (합성 데이터)."""

from datetime import date

import pytest

from watt_data.query import registry
from watt_data.query.common import ToolError, ToolResult, Usage
from watt_data.query.declaration import Tool, ToolCall
from watt_data.query.selection import FacilityInfo, Period


class FakeFrames:
    """registry가 쓰는 `facilities`·`facility_periods`만 둔 가짜."""

    facilities = (
        FacilityInfo("XA-PV01", "가나태양광", "", "보령발전본부", "지상형"),
        FacilityInfo("XA-PV02", "다라태양광", "", "보령발전본부", "건물형"),
        FacilityInfo("XB-PV01", "마바태양광", "", "신보령발전본부", "지상형"),
    )
    facility_periods = {
        "XA-PV01": (date(2023, 11, 1), date(2026, 8, 31)),
        "XA-PV02": (date(2026, 4, 1), date(2026, 8, 31)),
        "XB-PV01": (date(2023, 11, 1), date(2026, 8, 31)),
    }


FRAMES = FakeFrames()
TOOLS = {tool.spec.name: tool for tool in registry.TOOLS}


def _prepare(name, args):
    return registry.prepare(TOOLS[name], args, FRAMES)


def test_prepare_fills_defaults_and_expands_headquarters():
    call = _prepare(
        "get_generation", {"start_date": "2026-03", "end_date": "2026-04", "facility_ids": ["보령발전본부"]}
    )
    assert isinstance(call, ToolCall)
    assert call.args["value_basis"] == "보정"
    assert call.period == call.window == Period(date(2026, 3, 1), date(2026, 4, 30)) and not call.clipped
    assert call.selection.facility_ids == ("XA-PV01", "XA-PV02")
    assert call.members.included == ("XA-PV01", "XA-PV02") and call.members.excluded == ()
    assert call.member_coverage == ("full", "partial")


def test_prepare_excludes_facility_before_its_data_and_clips_period():
    call = _prepare("get_capacity_factor", {"start_date": "2023-10-15", "end_date": "2023-12-31"})
    assert call.clipped and call.window == Period(date(2023, 11, 1), date(2023, 12, 31))
    assert call.members.included == ("XA-PV01", "XB-PV01")
    assert [e.facility_id for e in call.members.excluded] == ["XA-PV02"]
    assert call.args["metric"] == "이용률"


def test_prepare_period_entirely_outside_range():
    call = _prepare("get_settlement", {"start_date": "2027-01", "end_date": "2027-02"})
    assert call.window is None and call.clipped
    assert call.members.included == () and len(call.members.excluded) == 3


def test_tools_without_facilities_get_period_only():
    call = _prepare(
        "get_weather", {"metric": "강수량", "aggregation": "sum", "start_date": "2024-07", "end_date": "2024-07"}
    )
    assert call.window == Period(date(2024, 7, 1), date(2024, 7, 31))
    assert call.selection is None and call.members is None
    call = _prepare("list_facilities", {})
    assert call.period is None and dict(call.args) == {}


def test_install_type_selection_is_carried():
    call = _prepare("get_generation", {"start_date": "2026-05", "end_date": "2026-05", "facility_ids": ["건물형"]})
    assert call.selection.install_type_used and call.members.included == ("XA-PV02",)


def test_args_are_read_only():
    call = _prepare("get_smp", {"kind": "주간평균", "start_date": "2024-01", "end_date": "2024-01"})
    with pytest.raises(TypeError):
        call.args["kind"] = "최대"


@pytest.mark.parametrize(
    ("name", "args", "code", "field"),
    [
        ("get_generation", [], "bad_arguments", None),
        ("get_generation", {"start_date": "2024-01"}, "bad_arguments", None),  # end_date 누락
        ("get_generation", {"start_date": "2024-01", "end_date": "2024-02", "by_month": True}, "bad_arguments", "by_month"),
        ("get_generation", {"start_date": "2024-01", "end_date": "2024-02", "headquarters": "보령발전본부"}, "bad_arguments", "headquarters"),
        ("get_generation", {"start_date": "20240101", "end_date": "2024-02"}, "bad_arguments", "start_date"),
        ("get_generation", {"start_date": "2024-02-30", "end_date": "2024-03"}, "bad_date", "start_date"),
        ("get_generation", {"start_date": "2024-03", "end_date": "2024-02"}, "reversed_period", "start_date"),
        ("get_generation", {"start_date": "2024-01", "end_date": "2024-02", "facility_ids": ["없는설비"]}, "unknown_facility", "facility_ids"),
        ("get_weather", {"metric": "SMP", "aggregation": "mean", "start_date": "2024-01", "end_date": "2024-01"}, "bad_arguments", "metric"),
        ("get_daily_ranking", {"metric": "발전량", "start_date": "2024-01", "end_date": "2024-01", "n": 0}, "bad_arguments", "n"),
        ("get_daily_ranking", {"metric": "발전량", "start_date": "2024-01", "end_date": "2024-01", "n": 32}, "bad_arguments", "n"),
        ("get_daily_ranking", {"metric": "발전량", "start_date": "2024-01", "end_date": "2024-01", "threshold": 10}, "bad_arguments", "threshold"),
        ("refuse", {"reason": "maybe"}, "bad_arguments", "reason"),
    ],
)  # fmt: skip
def test_input_errors_are_objects(name, args, code, field):
    error = _prepare(name, args)
    assert isinstance(error, ToolError) and error.code == code and error.field == field


def test_enum_error_lists_valid_values():
    error = _prepare("get_smp", {"kind": "평균", "start_date": "2024-01", "end_date": "2024-01"})
    assert error.valid == ("주간평균", "일가중평균", "단순평균", "최대", "최소")


def test_condition_triple_given_together_passes():
    args = {"metric": "발전량", "start_date": "2024-05", "end_date": "2024-05",
            "condition_metric": "평균풍속", "operator": "<=", "threshold": 3}  # fmt: skip
    call = _prepare("get_daily_ranking", args)
    assert isinstance(call, ToolCall) and call.args["n"] == 10 and call.args["order"] == "top"


def test_call_unknown_tool_and_not_implemented(monkeypatch):
    error = registry.call("get_rec", {}, FRAMES)
    assert error.code == "unknown_tool" and "refuse" in error.valid
    # 실행 함수가 없는 도구는 not_implemented. 실제 도구가 구현돼도 깨지지 않게 가짜 등록으로 본다
    tools = {**registry._BY_NAME, "list_facilities": Tool(TOOLS["list_facilities"].spec)}
    monkeypatch.setattr(registry, "_BY_NAME", tools)
    assert registry.call("list_facilities", {}, FRAMES).code == "not_implemented"


def test_call_runs_registered_tool(monkeypatch):
    seen = []

    def run(call, frames):
        seen.append(call)
        return ToolResult(call.tool, (), (), Usage(call.members.included, None, None, ()), "none")

    tools = {**registry._BY_NAME, "get_settlement": Tool(TOOLS["get_settlement"].spec, run)}
    monkeypatch.setattr(registry, "_BY_NAME", tools)
    result = registry.call("get_settlement", {"start_date": "2024-01", "end_date": "2024-01"}, FRAMES)
    assert isinstance(result, ToolResult) and seen[0].members.included == ("XA-PV01", "XB-PV01")


DASHES = ["\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2212", "\ufe63", "\uff0d"]


@pytest.mark.parametrize("dash", DASHES)
@pytest.mark.parametrize(
    ("start", "end"), [("2026-03-05", "2026-04-15"), ("2026-03", "2026-04"), ("2026-03", "2026-04-15")]
)
def test_prepare_normalizes_dash_characters_in_start_and_end(dash, start, end):
    ascii_call = _prepare("get_generation", {"start_date": start, "end_date": end})
    call = _prepare("get_generation", {"start_date": start.replace("-", dash), "end_date": end.replace("-", dash)})
    assert isinstance(call, ToolCall) and call.period == ascii_call.period
    assert (call.args["start_date"], call.args["end_date"]) == (start, end)


@pytest.mark.parametrize("dash", DASHES)
def test_prepare_leaves_facility_ids_and_free_text_untouched(dash):
    ids = [f"XA{dash}PV01"]
    call = _prepare("get_generation", {"start_date": "2026-03", "end_date": "2026-04", "facility_ids": ids})
    assert isinstance(call, ToolCall) and call.args["facility_ids"] == ids  # 설비 이름 해석은 기호를 따로 무시한다
    refuse = _prepare("refuse", {"reason": "item_not_in_data", "requested": f"2024{dash}06 인버터 효율"})
    assert isinstance(refuse, ToolCall) and refuse.args["requested"] == f"2024{dash}06 인버터 효율"


def test_prepare_still_rejects_other_date_separators():
    assert isinstance(_prepare("get_generation", {"start_date": "2026/03", "end_date": "2026-04"}), ToolError)
