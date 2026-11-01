"""ai 테스트 공용 fixture. plan_accuracy: 합성 설비표 + registry 선언(제공 데이터 없이 동작)."""

import pytest

from watt_ai.eval.plan_accuracy.normalize import Normalizer
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo


@pytest.fixture(scope="session")
def pa_tools():
    return registry.declarations()


@pytest.fixture(scope="session")
def pa_hq(pa_tools):
    decl = next(t for t in pa_tools if t["function"]["name"] == "list_facilities")["function"]
    return tuple(decl["parameters"]["properties"]["headquarters"]["enum"])


@pytest.fixture(scope="session")
def pa_norm(pa_tools, pa_hq):
    hq_a, hq_b = pa_hq
    master = (
        FacilityInfo("AA-X01", "가람태양광#1", "가람 #1 태양광", hq_a, "지상형"),
        FacilityInfo("AA-X02", "가람 수상태양광", "", hq_a, "수상형"),
        FacilityInfo("BB-X01", "나래태양광", "나래 태양광", hq_b, "지상형"),
    )
    return Normalizer(pa_tools, master)
