"""설치유형 규칙(`planning.repair_types`): 유형 비교에서 빠진 유형 호출을 채운다. 합성 유형 이름·문장과 먼 연도만 쓴다."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

import pytest

from watt_ai.core.planning import PlannedCall
from watt_ai.core.planning.repair_types import fill_install_types, mentioned_types

MEMBERS = {
    "산지형": frozenset({"XA-1", "XA-2"}),
    "해상형": frozenset({"XB-1"}),
    "옥상형": frozenset({"XC-1"}),
}
TYPES = frozenset(MEMBERS)


@dataclass(frozen=True)
class Ctx:
    text: str
    type_members: Mapping[str, frozenset[str]] = field(default_factory=lambda: MEMBERS)


def util(*ids, **extra):
    args = {"start_date": "2099-01", "end_date": "2099-12", **extra}
    return PlannedCall("get_capacity_factor", {**args, "facility_ids": list(ids)} if ids else args)


def test_types_are_read_by_name_or_stem_in_question_order():
    assert mentioned_types("해상 설비와 산지형 설비", TYPES) == ["해상형", "산지형"]


def test_missing_type_is_cloned_from_the_called_one():
    calls = fill_install_types(
        Ctx("2099년 해상 태양광은 산지형 대비 이용률이 어때?"), (util("해상형", value_basis="보정"),)
    )
    assert [c.args["facility_ids"] for c in calls] == [["해상형"], ["산지형"]]
    assert all(c.args["value_basis"] == "보정" for c in calls)


@pytest.mark.parametrize(
    ("text", "calls"),
    [
        ("2099년 해상 태양광 이용률", (util("해상형"),)),  # 유형 하나만 말함
        ("2099년 해상형과 산지형 이용률", (util("해상형"),)),  # 비교 어휘 없음
        ("2099년 해상형을 빼고 산지형 대비 이용률", (util("해상형"),)),  # 제외
        ("2099년 해상형이 산지형보다 낮나?", (util("XA-1"),)),  # 설비 ID로 범위를 넣음
        ("2099년 해상형이 산지형보다 낮나?", (util("XB-1", "XA-1"),)),  # 유형 설비 합과 다른 ID 목록
        ("2099년 해상형이 산지형보다 낮나?", (util(),)),  # 전체
        ("2099년 해상형이 산지형보다 낮나?", (util("해상형"), util("산지형"))),  # 이미 둘 다
    ],
)
def test_calls_are_left_alone_when_unsure(text, calls):
    assert fill_install_types(Ctx(text), calls) == calls


def _split_args(calls):
    return [c.args["facility_ids"] for c in calls]


def test_merged_type_names_are_split_per_type():
    calls = fill_install_types(Ctx("2099년 해상형이 산지형보다 이용률이 낮나?"), (util("산지형", "해상형"),))
    assert _split_args(calls) == [["해상형"], ["산지형"]]


def test_ids_equal_to_the_types_members_are_split_per_type():
    calls = fill_install_types(Ctx("2099년 해상형이 산지형보다 이용률이 낮나?"), (util("XB-1", "XA-1", "XA-2"),))
    assert _split_args(calls) == [["해상형"], ["산지형"]]
