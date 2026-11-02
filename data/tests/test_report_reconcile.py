"""집계 연결 검사와 독립 재계산 대조(합성 입력, 값은 지어낸 값).

- 집계 연결: 본문 숫자를 조금씩 바꿔 넣으면 해당 항목에서 `aggregate_mismatch`로 멈춘다(금액 0.01원 기준).
- 독립 재계산: 같은 기간·설비를 채점 경로 도구(`get_generation`·`get_settlement`·`get_capacity_factor`)로 따로 계산해
  본문 요약 지표와 맞춘다. 두 구현이 같은 계산 관례(README 59~66행)를 따르는지 보는 것이다.
"""

from __future__ import annotations

import copy
from datetime import date

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import registry
from watt_data.query.frames import load_frames
from watt_data.report import AlertSnapshot, ReportCheckFailed, build_report_body
from watt_data.report.inputs import load_report_data
from watt_data.report.period import Window
from watt_data.report.reconcile import aggregate_check

EMPTY = AlertSnapshot("monitoring", "TEST-LOAD", None, "test-rule", ())
WINDOW = Window(date(2024, 5, 6), date(2024, 5, 12))
COMPARE = (Window(date(2024, 4, 29), date(2024, 5, 5)), ("BR-PV01", "SB-PV01"))


@pytest.fixture
def made(report_dir):
    doc = build_report_body("weekly", "2024-05-06", alerts=EMPTY, data_dir=report_dir)
    return doc, load_report_data(report_dir).cut(WINDOW.end)


def run(doc, data):
    return aggregate_check(doc, data, WINDOW, COMPARE, expected_missing=1)


def kpi(doc, key):
    return next(k for k in doc["kpis"] if k["key"] == key)


def test_clean_body_passes(made):
    doc, data = made
    result = run(doc, data)
    assert result["result"] == "pass" and result["detail"]["checked"] > 20
    assert result["detail"]["max_abs_diff_won"] < 0.01


@pytest.mark.parametrize(("delta", "ok"), [(0.005, True), (0.02, False)])
def test_settlement_tolerance_is_one_cent(made, delta, ok):
    doc, data = made
    doc = copy.deepcopy(doc)
    kpi(doc, "settlement")["value"]["value"] += delta
    if ok:
        assert run(doc, data)["result"] == "pass"
    else:
        with pytest.raises(ReportCheckFailed) as err:
            run(doc, data)
        assert (err.value.stage, err.value.error_code, err.value.detail["item"]) == (
            "aggregate_check",
            "aggregate_mismatch",
            "kpis.settlement",
        )


TAMPERS = [
    # (본문에서 바꿀 칸을 고르는 함수 → (dict, 키), 넣을 값, 걸려야 하는 항목)
    (lambda d: (d["facility_table"][2]["generation"], "value"), "+0.00002", "facility_table.SB-PV01.generation"),
    (lambda d: (d["daily"][3]["generation"], "value"), 1.0, "daily.2024-05-09"),
    (lambda d: (kpi(d, "missing_rows")["value"], "value"), 0, "kpis.missing_rows"),
    (lambda d: (d["checks"]["missing_rows"], "facility_days"), 2, "checks.missing_rows"),
    (lambda d: (kpi(d, "generation")["compare"][0]["value"], "value"), 1.0, "kpis.generation.compare.value"),
    (lambda d: (kpi(d, "capacity_factor")["value"], "value"), 1.0, "kpis.capacity_factor"),
    (lambda d: (d["smp"]["current"], "value"), 1.0, "smp.current"),
]


@pytest.mark.parametrize(("pick", "new", "item"), TAMPERS, ids=[t[2] for t in TAMPERS])
def test_tampered_body_is_caught(made, pick, new, item):
    doc, data = made
    doc = copy.deepcopy(doc)
    target, key = pick(doc)
    target[key] = target[key] + float(new) if isinstance(new, str) else new  # "+x"는 원래 값에 더한다
    with pytest.raises(ReportCheckFailed) as err:
        run(doc, data)
    assert err.value.detail["item"] == item


def _tool_values(frames, ids, start, end):
    args = {"facility_ids": list(ids), "start_date": start, "end_date": end}
    out = {}
    for name, label in (
        ("get_generation", "기간 합계"),
        ("get_settlement", "기간 합계"),
        ("get_capacity_factor", "기간 평균 이용률"),
    ):
        result = registry.call(name, args, frames)
        assert hasattr(result, "values"), result
        out[name] = next(v.value for v in result.values if v.label == label)
    return out


def _assert_same_as_tools(doc, frames):
    tools = _tool_values(frames, doc["facilities"]["ids"], doc["period"]["start"], doc["period"]["end"])
    assert kpi(doc, "generation")["value"]["value"] * 1000 == pytest.approx(tools["get_generation"], abs=1e-6)
    assert kpi(doc, "settlement")["value"]["value"] == pytest.approx(tools["get_settlement"], abs=0.01)
    assert kpi(doc, "capacity_factor")["value"]["value"] == pytest.approx(tools["get_capacity_factor"], abs=1e-9)


def test_same_numbers_as_grading_tools(made, report_dir):
    doc, _ = made
    _assert_same_as_tools(doc, load_frames(report_dir))


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음")
@pytest.mark.parametrize("start", ["2023-11-13", "2024-07-01", "2025-02-24", "2026-04-06", "2026-08-17"])
def test_real_data_same_numbers_as_grading_tools(start):
    """실제 제공 데이터: 본문과 채점 도구가 같은 값을 낸다(기대값을 적지 않고 두 계산을 서로 맞춘다)."""
    _assert_same_as_tools(build_report_body("weekly", start, alerts=EMPTY), load_frames())
