"""순위 바로잡기(`planning.repair_rank`): 조건 순위 다시 세우기, 순위 방향. 합성 문장과 먼 연도만 쓴다."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from watt_ai.core.planning import PlannedCall
from watt_ai.core.planning.repair_rank import conditions, rank_condition, rank_order


@dataclass(frozen=True)
class Ctx:
    text: str
    facilities: list[str] | None = None


def rank(**args):
    return PlannedCall(
        "get_daily_ranking", {"metric": "발전량", "start_date": "2099-01", "end_date": "2099-02", **args}
    )


DUMMY = (PlannedCall("get_generation", {"start_date": "2099-01-01", "end_date": "2099-01-01"}),)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("최저기온 -3℃ 이하인 날", ("최저기온", "<=", -3)),
        ("SMP가 150원/kWh 넘는 날", ("SMP", ">", 150)),
        ("일조시간 4.5시간 초과인 날", ("일조시간", ">", 4.5)),
        ("강수 15mm 이상이었던 날", ("강수량", ">=", 15)),
        ("기온이 12도보다 낮은 날", ("평균기온", "<", 12)),
        ("최고 기온 28℃ 미만", ("최고기온", "<", 28)),
    ],
)
def test_condition_clause_is_read_from_general_words(text, expected):
    (found,) = conditions(text)
    assert (found.metric, found.operator, found.threshold) == expected


def test_condition_ranking_replaces_a_plan_without_that_condition():
    ctx = Ctx("2099년 1월부터 2월까지 최저기온 -3℃ 이하인 날 중에서 가람 #1 발전 실적 하위 4일", ["XA-1"])
    (call,) = rank_condition(ctx, DUMMY)
    assert dict(call.args) == {
        "metric": "발전량",
        "start_date": "2099-01-01",
        "end_date": "2099-02-28",
        "facility_ids": ["XA-1"],
        "order": "bottom",
        "n": 4,
        "condition_metric": "최저기온",
        "operator": "<=",
        "threshold": -3,
    }


def test_condition_ranking_keeps_a_plan_that_already_has_it():
    ctx = Ctx("2099년 1~2월 강수 15mm 이상이었던 날 중 SMP 상위 3일")
    good = (rank(metric="SMP", n=3, condition_metric="강수량", operator=">=", threshold=15),)
    assert rank_condition(ctx, good) == good


@pytest.mark.parametrize(
    ("text", "facilities"),
    [
        ("2099년 1~2월 강수 15mm 이상이었던 날 중 발전량 상위 3일", None),  # 설비 범위를 읽지 못함
        ("강수 15mm 이상이었던 날 중 SMP 상위 3일", []),  # 기간 없음
        ("2099년 1~2월 강수 15mm 이상이고 일조 5시간 이상이었던 날 중 SMP 상위 3일", []),  # 조건 둘
        ("2099년 1~2월 SMP 상위 3일 중 강수 15mm 이상이었던 날", []),  # 순위가 조건보다 앞
        ("2099년 1~2월 강수 15mm 이상이었던 날 중 발전 효율(kWh/MJ) 상위 3일", []),  # 효율 지표
    ],
)
def test_condition_ranking_is_left_alone_when_unsure(text, facilities):
    assert rank_condition(Ctx(text, facilities), DUMMY) == DUMMY


def test_order_follows_the_only_direction_word():
    (low,) = rank_order(Ctx("2099년 1월 발전량 낮은 날 3개"), (rank(n=3),))
    assert low.args["order"] == "bottom"
    (high,) = rank_order(Ctx("2099년 1월 발전량 많았던 날 3개"), (rank(n=3, order="bottom"),))
    assert "order" not in high.args


@pytest.mark.parametrize(
    "text",
    [
        "2099년 1월 SMP 가장 비쌌던 날과 가장 쌌던 날",  # 두 방향
        "2099년 1월 기온 낮은 날 중 발전량 3일",  # 조건 질문
    ],
)
def test_order_is_left_alone_when_unsure(text):
    calls = (rank(n=1),)
    assert rank_order(Ctx(text), calls) == calls


def conditioned(**args):
    return rank(**{"n": 4, "condition_metric": "일조시간", "operator": ">=", "threshold": 6, **args})


def test_condition_ranking_order_reads_only_after_the_threshold():
    (low,) = rank_order(Ctx("2099년 일조가 넉넉한(6시간 이상) 날인데 발전량이 처졌던, 즉 적었던 4일"), (conditioned(),))
    assert low.args["order"] == "bottom"
    (high,) = rank_order(Ctx("2099년 일조 6시간 이상 되는 날 중 발전량 많았던 4일"), (conditioned(order="bottom"),))
    assert "order" not in high.args


@pytest.mark.parametrize(
    ("text", "call"),
    [
        ("2099년 일조 많은 날 중 발전량 4일", conditioned()),  # 기준값이 질문에 없다(방향 어휘는 조건 쪽)
        ("2099년 일조 6시간 이상 되는 날 중 발전량 높은 날과 낮은 날", conditioned()),  # 기준값 뒤 두 방향
        ("2099년 일조 6시간 이상, 발전량 적었던 4일", conditioned(threshold="6")),  # 기준값이 숫자가 아님
        ("2099년 일조 낮은 날 6시간 이상 중 발전량 4일", conditioned()),  # 방향 어휘가 기준값 앞에만 있다
    ],
)
def test_condition_ranking_order_is_left_alone_when_unsure(text, call):
    assert rank_order(Ctx(text), (call,)) == (call,)
