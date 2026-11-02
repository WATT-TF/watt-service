"""거부 사유·대안 문장(`core.refusal_text`): 구체적인 대안부터 고른다. 합성 데이터만 쓴다."""

from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from watt_ai.core.execution import ExecutedCall
from watt_ai.core.planning import PlannedCall
from watt_ai.core.refusal_text import refusal_alternative, refusal_reason
from watt_data.query.common import ToolResult, Usage
from watt_data.query.records import AvailableItem, Refusal
from watt_data.query.selection import SUPPORTED_END, FacilityInfo


def _fakes():
    path = Path(__file__).with_name("assembly_fakes.py")
    spec = importlib.util.spec_from_file_location("assembly_fakes", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("assembly_fakes", module)
    spec.loader.exec_module(module)
    return module


fx = _fakes()
NO_PERIODS = SimpleNamespace(facility_periods={})
LATE_FACILITY = SimpleNamespace(
    facility_periods={"AA-PV09": (date(2026, 4, 1), SUPPORTED_END)},
    facilities=(FacilityInfo("AA-PV09", "가나태양광", "가나사업", "다라본부", "지상"),),
)
FACILITY_EVIDENCE = ({"filter": "설비ID in [AA-PV09] and 2024-01-01<=일자<=2024-01-31"},)


def call(start: str, end: str, facilities=("AA-PV09",)) -> ExecutedCall:
    args = {"start_date": start, "end_date": end, "facility_ids": list(facilities)}
    usage = Usage(tuple(facilities), None, None, ())
    return ExecutedCall(PlannedCall("get_generation", args), ToolResult("get_generation", (), (), usage, "none"))


def refused(reason: str, items=()) -> ExecutedCall:
    usage = Usage((), None, None, (), used_facilities=())
    refusal = Refusal(reason, "요청 원문 77", None, None, tuple(items))
    return ExecutedCall(
        PlannedCall("refuse", {"reason": reason}), ToolResult("refuse", (), (), usage, "none", refusal=refusal)
    )


def test_reason_sentences():
    assert "항목" in refusal_reason([refused("item_not_in_data")])
    assert "기간 밖" in refusal_reason([refused("period_out_of_range")])
    assert "기간 밖" in refusal_reason([call("2031-01", "2031-01")])
    assert "조건" in refusal_reason([call("2024-01", "2024-01")])


def test_item_alternative_uses_only_categories_with_data():
    items = (AvailableItem("발전량", date(2024, 1, 1), date(2024, 1, 2)),)
    text = refusal_alternative([refused("item_not_in_data", items)], (), NO_PERIODS)
    assert "발전량·설비 정보" in text and "기상" not in text and "77" not in text


def test_facility_period_comes_before_common_period():
    text = refusal_alternative([call("2024-01", "2024-01")], FACILITY_EVIDENCE, LATE_FACILITY)
    assert text.startswith("AA-PV09 데이터는 2026년 4월 1일부터")


def test_facility_named_by_name_gets_its_data_period():
    text = refusal_alternative([call("2024-01", "2024-01", ("가나태양광",))], FACILITY_EVIDENCE, LATE_FACILITY)
    assert text.startswith("AA-PV09 데이터는 2026년 4월 1일부터")


def test_facility_not_in_evidence_is_not_cited():
    weather_only = ({"filter": "2024-01-01<=일자<=2024-01-31"},)
    text = refusal_alternative([call("2024-01", "2024-01")], weather_only, LATE_FACILITY)
    assert text.startswith("제공 데이터는 2023년 11월 1일부터")


def test_group_or_unknown_name_gets_common_period():
    for name in ("다라본부", "없는 설비"):
        text = refusal_alternative([call("2024-01", "2024-01", (name,))], FACILITY_EVIDENCE, LATE_FACILITY)
        assert text.startswith("제공 데이터는 2023년 11월 1일부터")


def test_out_of_support_request_gets_common_period_even_with_named_facility():
    text = refusal_alternative([call("2031-01", "2031-01")], (), LATE_FACILITY)
    assert text.startswith("제공 데이터는 2023년 11월 1일부터 2026년 8월 31일까지")


def test_metric_span_requires_its_column_in_evidence(tmp_path):
    frames = fx.synthetic_frames(tmp_path, [f"2025-01-{d:02d}" for d in range(1, 32)])
    usage = Usage((), None, None, ("발전량",))
    item = ExecutedCall(
        PlannedCall("get_x", {"start_date": "2024-01", "end_date": "2024-01"}),
        ToolResult("get_x", (), (), usage, "none"),
    )
    assert refusal_alternative([item], [{"columns": ["발전량_kWh"]}], frames).startswith("발전량 데이터는")
    assert refusal_alternative([item], [{"columns": ["다른열"]}], frames).startswith("제공 데이터는")
