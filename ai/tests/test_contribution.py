"""기여 분석 연결(`core.contribution`) — 발동 조건(월별 시계열 정산액·발전량·SMP 각 1개), figure 변환, 조립 연결.

합성 값만 쓴다. 비·몫 계산과 "나눌 수 있는가" 판정 자체는 data `test_contribution.py`가 본다.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from watt_ai.core.assembly import assemble
from watt_ai.core.contribution import contribution_figures
from watt_data.query import registry
from watt_data.query.common import ToolResult
from watt_data.query.contribution import contribution
from watt_data.query.frames import Frames


def _fakes():
    path = Path(__file__).with_name("assembly_fakes.py")
    spec = importlib.util.spec_from_file_location("assembly_fakes", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("assembly_fakes", module)
    spec.loader.exec_module(module)
    return module


fx = _fakes()
WINDOW = {"start_date": "2024-07-01", "end_date": "2024-09-30"}
# 달마다 하루(기간 양끝 포함). 값 = (설비당 kWh, SMP). 정산액 7월 1,000·8월 4,500·9월 2,000 → 최고 8월
DAYS = {"2024-07-01": (10, 100), "2024-08-15": (30, 150), "2024-09-30": (20, 100)}
ANALYSIS_UNITS = ["원", "kWh", "원/kWh", "원/kWh", "배", "배", "배", "%", "%"]


@pytest.fixture
def frames(tmp_path) -> Frames:
    """BR-PV01·BR-PV02 같은 날 행, SMP는 날마다 다르다."""
    facilities = ("BR-PV01", "BR-PV02")
    rows = [
        f"{f},가나태양광,보령발전본부,지상형,{d},100,{kwh},0.1,N,{kwh},"
        for f in facilities
        for d, (kwh, _) in DAYS.items()
    ]
    master = fx.MASTER + "BR-PV02,가나태양광,가나 태양광,보령발전본부,지상형\n"
    smp = [f"{d},{price},{price},{price},{price},{price}" for d, (_, price) in DAYS.items()]
    texts = {
        "00_설비마스터.csv": master,
        fx.GEN_FILE: "\n".join((fx.GEN_HEADER, *rows)) + "\n",
        fx.WEATHER_FILE: "ASOS지점,일자\n",
        fx.SMP_FILE: "\n".join((fx.SMP_HEADER, *smp)) + "\n",
        "04_통합_설비일별_발전x기상xSMP.csv": "설비ID,일자\n",
    }
    paths = {}
    for name, text in texts.items():
        path = tmp_path / name
        path.write_text("﻿" + text, encoding="utf-8")
        paths[name[:2]] = path
    return Frames(paths)


def _monthly(frames, metric, window=WINDOW, facility_ids=("BR-PV01",), **extra):
    args = {"metric": metric, **window, **extra}
    if metric != "SMP":
        args["facility_ids"] = list(facility_ids)
    result = registry.call("get_monthly_series", args, frames)
    assert isinstance(result, ToolResult), result
    return fx.executed("get_monthly_series", args, result)


def _three(frames, **smp_extra):
    return [_monthly(frames, "추정정산액"), _monthly(frames, "발전량"), _monthly(frames, "SMP", **smp_extra)]


def _offsets(executed):
    offsets, total = [], 0
    for item in executed:
        offsets.append(total)
        total += len(item.result.evidence)
    return offsets


def test_three_monthly_series_give_the_data_values_as_figures(frames):
    executed = _three(frames)
    figures, result = contribution_figures(executed, _offsets(executed), frames)
    expected = contribution(*(item.result for item in executed), frames)
    assert result == expected and result.reason is None and result.month == "2024-08"
    assert [(f.name, f.value, f.unit, f.formula) for f in figures] == [
        (r.label, r.value, r.unit, r.formula) for r in expected.values
    ]
    assert [f.unit for f in figures] == ANALYSIS_UNITS
    assert all((f.facility_id, f.period_start, f.period_end) == (None, None, None) for f in figures)


def test_source_ref_points_at_the_settlement_call_evidence_whatever_the_call_order(frames):
    settlement, generation, smp = _three(frames)
    executed = [smp, generation, settlement]
    offsets = _offsets(executed)
    figures, result = contribution_figures(executed, offsets, frames)
    assert result is not None
    assert {f.source_ref for f in figures} == {offsets[2] + row.evidence for row in result.values}
    source = [e for item in executed for e in item.result.evidence][figures[0].source_ref]
    assert source == settlement.result.evidence[result.values[0].evidence]


@pytest.mark.parametrize(
    "case",
    ["no_smp", "two_generation", "smp_max", "other_period", "other_facilities", "other_tool"],
)
def test_calls_that_do_not_fit_the_trigger_give_nothing(frames, case):
    settlement, generation, smp = _three(frames)
    july = {"start_date": "2024-07-01", "end_date": "2024-08-31"}
    smp_args = {"kind": "주간평균", **WINDOW}
    executed = {
        "no_smp": [settlement, generation],
        "two_generation": [settlement, generation, _monthly(frames, "발전량", facility_ids=("BR-PV02",)), smp],
        "smp_max": [settlement, generation, _monthly(frames, "SMP", aggregation="max")],
        "other_period": [settlement, generation, _monthly(frames, "SMP", window=july)],
        "other_facilities": [settlement, _monthly(frames, "발전량", facility_ids=("BR-PV01", "BR-PV02")), smp],
        "other_tool": [
            settlement,
            generation,
            fx.executed("get_smp", smp_args, registry.call("get_smp", smp_args, frames)),
        ],
    }[case]
    assert contribution_figures(executed, _offsets(executed), frames) == ([], None)


def test_smp_mean_aggregation_written_out_still_triggers(frames):
    executed = _three(frames, aggregation="mean")
    figures, result = contribution_figures(executed, _offsets(executed), frames)
    assert result is not None and len(figures) == len(ANALYSIS_UNITS)


def test_assemble_appends_the_figures_and_keeps_the_analysis(frames):
    executed = _three(frames)
    assembled = assemble(executed, fx.judgement(), frames)
    assert assembled.contribution is not None and assembled.contribution.month == "2024-08"
    tail = assembled.figures[-len(ANALYSIS_UNITS) :]
    assert [f["unit"] for f in tail] == ANALYSIS_UNITS
    assert [f["name"] for f in tail] == [r.label for r in assembled.contribution.values]


def test_assemble_keeps_equal_valued_figures_of_a_one_month_window(frames):
    """한 달 기간은 `no_change`: 비 3개가 모두 1, 가중 SMP 그 달 = 기간. 값이 같아도 7개 모두 남는다."""
    august = {"start_date": "2024-08-01", "end_date": "2024-08-31"}
    executed = [_monthly(frames, metric, window=august) for metric in ("추정정산액", "발전량", "SMP")]
    assembled = assemble(executed, fx.judgement(), frames)
    analysis = assembled.contribution
    assert analysis is not None and analysis.reason == "no_change"
    assert len(analysis.values) == len(ANALYSIS_UNITS) - 2
    tail = assembled.figures[-len(analysis.values) :]
    assert [f["name"] for f in tail] == [r.label for r in analysis.values]
    assert [f["value"] for f in tail if f["unit"] == "배"] == [1.0, 1.0, 1.0]


def test_assemble_without_the_trigger_has_no_analysis(frames):
    executed = _three(frames)[:2]
    assembled = assemble(executed, fx.judgement(), frames)
    assert assembled.contribution is None
    assert not any(f["unit"] in ("배", "%") for f in assembled.figures)
