"""원인 규칙(`planning.repair_reason`): 이유를 묻는 두 기간 비교에 기상 비교 호출을 더한다. 합성 문장과 먼 연도만 쓴다."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from watt_ai.core.planning import PlannedCall
from watt_ai.core.planning.repair_reason import REASON_WEATHER, add_reason_weather, compared_spans


@dataclass(frozen=True)
class Ctx:
    text: str


def util(start, end, **extra):
    return PlannedCall("get_capacity_factor", {"start_date": start, "end_date": end, **extra})


PAIR = (util("2099-01", "2099-02", metric="kwh_per_mj"), util("2099-09", "2099-10", metric="kwh_per_mj"))


def test_weather_is_added_for_both_periods_when_reason_is_asked():
    calls = add_reason_weather(Ctx("2099년 겨울과 가을 kWh/MJ를 견줘 줘. 가을이 처지는 원인은?"), PAIR)
    added = calls[len(PAIR) :]
    assert all(c.tool == "get_weather" for c in added)
    assert [(c.args["metric"], c.args["start_date"]) for c in added] == [
        *((metric, "2099-01-01") for metric, _ in REASON_WEATHER),
        *((metric, "2099-09-01") for metric, _ in REASON_WEATHER),
    ]
    assert {c.args["end_date"] for c in added} == {"2099-02-28", "2099-10-31"}


@pytest.mark.parametrize(
    ("text", "calls"),
    [
        ("2099년 겨울과 가을 kWh/MJ를 견줘 줘", PAIR),  # 이유를 묻지 않음
        ("기상으로 설명해 줘", PAIR),  # "설명"만으로는 원인 질문으로 보지 않는다
        ("왜 다른가?", PAIR[:1]),  # 비교 호출이 하나
        ("왜 다른가?", (PAIR[0], util("2099-01", "2099-02", metric="kwh_per_mj", facility_ids=["XA-1"]))),  # 기간 같음
        ("왜 다른가?", (PAIR[0], util("2099-09", "2099-10"))),  # 종류가 다름(지표 인자 차이)
        (
            "왜 다른가?",
            (
                PlannedCall("get_smp", {"start_date": "2099-01", "end_date": "2099-01"}),
                PlannedCall("get_smp", {"start_date": "2099-02", "end_date": "2099-02"}),
            ),
        ),  # 설비 실적이 아닌 비교
    ],
)
def test_weather_is_not_added_when_unsure(text, calls):
    assert add_reason_weather(Ctx(text), calls) == calls


def test_existing_weather_call_for_that_period_is_kept_once():
    have = PlannedCall(
        "get_weather",
        {"metric": "평균기온", "aggregation": "mean", "start_date": "2099-01-01", "end_date": "2099-02-28"},
    )
    calls = add_reason_weather(Ctx("이유는?"), (*PAIR, have))
    temps = [c for c in calls if c.tool == "get_weather" and c.args["metric"] == "평균기온"]
    assert len(temps) == 2  # 겨울은 원래 호출, 가을만 더함


def test_compared_spans_needs_exactly_one_pair():
    assert compared_spans((*PAIR, util("2099-03", "2099-04", metric="kwh_per_mj"))) == []
    assert len(compared_spans(PAIR)) == 2
