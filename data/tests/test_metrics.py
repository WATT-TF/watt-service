"""query.metrics: 지표 표가 확정 스키마·06 단위와 맞는지."""

import pytest

from watt_contracts import UNITS
from watt_data.query import metrics as m


def test_output_metrics_have_06_units():
    assert all(metric.unit in UNITS for metric in m.OUTPUT_METRICS)
    assert m.names(m.OUTPUT_METRICS) == [
        "발전량", "이용률", "추정정산액",
        "일사량", "일조시간", "강수량", "평균기온", "최고기온", "최저기온", "평균습도",
        "SMP",
    ]  # fmt: skip


def test_condition_only_metrics_have_no_unit_and_are_not_outputs():
    # 조건 전용 지표의 이름은 test_tool_declarations.py의 독립 기대값(CONDITION)이 확인한다. 여기서는 표의 구조만 본다.
    condition_only = set(m.names(m.WEATHER_CONDITION_ONLY))
    assert len(condition_only) == 2
    assert all(x.unit is None for x in m.WEATHER_CONDITION_ONLY)
    assert condition_only.isdisjoint(m.names(m.OUTPUT_METRICS))
    assert condition_only <= set(m.names(m.CONDITION_METRICS))
    assert set(m.names(m.CONDITION_METRICS)) - set(m.names(m.OUTPUT_METRICS)) == condition_only
    assert len(m.CONDITION_METRICS) == 10  # 기상 9종 + SMP


def test_efficiency_only_in_capacity_and_ranking():
    efficiency = {"kwh_per_mj", "kwh_per_kw_mj"}
    assert efficiency <= set(m.names(m.CAPACITY_METRICS))
    assert efficiency <= set(m.names(m.RANKING_METRICS))
    assert efficiency.isdisjoint(m.names(m.OUTPUT_METRICS))
    assert {x.unit for x in m.EFFICIENCY_METRICS} == {"kWh/MJ", "kWh/kW/MJ"}


def test_metric_rejects_non_06_unit_and_missing_source():
    with pytest.raises(ValueError):
        m.Metric("풍속", m.WEATHER, "평균풍속_ms", "m/s", False)
    with pytest.raises(ValueError):
        m.Metric("x", m.WEATHER, None, "mm", False)


def test_smp_kinds_map_to_03_columns():
    assert m.SMP_KINDS["주간평균"] == m.SMP_METRIC.column == "SMP_주간평균_07to18"
    assert list(m.SMP_KINDS) == ["주간평균", "일가중평균", "단순평균", "최대", "최소"]
