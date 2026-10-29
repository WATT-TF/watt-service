"""query.metrics: 지표 표가 확정 스키마·06 단위와 맞는지."""

import pytest

from watt_contracts import UNITS
from watt_data.query import metrics as m

# 풍속·전운량 지표 이름. 이름 기대값은 누출 검사에 등록된 test_tool_declarations.py의 CONDITION 한 줄이
# 독립적으로 확인하므로, 여기서는 v1.0에서 추가된 단위(m/s·할)로 찾는다
WIND_CLOUD = [x.name for x in m.OUTPUT_METRICS if x.unit in ("m/s", "할")]


def test_output_metrics_have_06_units():
    assert all(metric.unit in UNITS for metric in m.OUTPUT_METRICS)
    assert m.names(m.OUTPUT_METRICS) == [
        "발전량", "이용률", "추정정산액",
        "일사량", "일조시간", "강수량", "평균기온", "최고기온", "최저기온", "평균습도",
        *WIND_CLOUD, "적설",
        "SMP",
    ]  # fmt: skip


def test_v10_units_make_wind_cloud_snow_outputs():
    """06 v1.0(2026-10-29)이 m/s·할·cm를 추가해 풍속·전운량·적설도 수치로 낸다. 조건 전용 지표는 없다."""
    units = {x.name: x.unit for x in m.OUTPUT_METRICS}
    assert [units[name] for name in (*WIND_CLOUD, "적설")] == ["m/s", "할", "cm"]
    assert all(m.METRICS[name].source == m.WEATHER and not m.METRICS[name].per_facility for name in WIND_CLOUD)
    assert all(x.unit is not None for x in m.METRICS.values())
    assert set(m.names(m.CONDITION_METRICS)) <= set(m.names(m.OUTPUT_METRICS))


def test_sparse_snow_is_output_only():
    """적설은 관측된 날만 값이 있어(빈 날 = 기록 없음) 조건 지표로 쓰지 않는다. 조건 지표는 기상 9종 + SMP 그대로."""
    assert [x.name for x in m.OUTPUT_METRICS if x.sparse] == ["적설"]
    assert "적설" not in m.names(m.CONDITION_METRICS)
    assert len(m.CONDITION_METRICS) == 10


def test_efficiency_only_in_capacity_and_ranking():
    efficiency = {"kwh_per_mj", "kwh_per_kw_mj"}
    assert efficiency <= set(m.names(m.CAPACITY_METRICS))
    assert efficiency <= set(m.names(m.RANKING_METRICS))
    assert efficiency.isdisjoint(m.names(m.OUTPUT_METRICS))
    assert {x.unit for x in m.EFFICIENCY_METRICS} == {"kWh/MJ", "kWh/kW/MJ"}


def test_metric_rejects_non_06_unit_and_missing_source():
    with pytest.raises(ValueError):
        m.Metric("풍속", m.WEATHER, "평균풍속_ms", "km/h", False)
    with pytest.raises(ValueError):
        m.Metric("x", m.WEATHER, None, "mm", False)


def test_smp_kinds_map_to_03_columns():
    assert m.SMP_KINDS["주간평균"] == m.SMP_METRIC.column == "SMP_주간평균_07to18"
    assert list(m.SMP_KINDS) == ["주간평균", "일가중평균", "단순평균", "최대", "최소"]
