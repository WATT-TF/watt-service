"""원인 해석 문장(`core.interpretation`): "추정" 표기, 값은 호출 결과에서만, 크고 작음만 본다. 합성 값과 먼 연도만 쓴다."""

from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

from watt_ai.core.interpretation import MAX_CHARS, interpret, reason_calls


def _fakes():
    path = Path(__file__).with_name("assembly_fakes.py")
    spec = importlib.util.spec_from_file_location("assembly_fakes", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("assembly_fakes", module)
    spec.loader.exec_module(module)
    return module


fx = _fakes()
WINTER = (date(2099, 1, 1), date(2099, 2, 28))
AUTUMN = (date(2099, 9, 1), date(2099, 10, 31))
SPANS = {WINTER: ("2099-01", "2099-02"), AUTUMN: ("2099-09", "2099-10")}


def gen(period, value):
    start, end = SPANS[period]
    res = fx.result([fx.total(value, period=period)], period=period)
    return fx.executed("get_generation", {"start_date": start, "end_date": end, "facility_ids": ["BR-PV01"]}, res)


def weather(period, metric, value, unit="°C"):
    res = fx.result(
        [fx.total(value, unit, "평균", period)], used=(), facility_tool=False, tool="get_weather", period=period
    )
    args = {"metric": metric, "aggregation": "mean", "start_date": str(period[0]), "end_date": str(period[1])}
    return fx.executed("get_weather", args, res)


def calls(winter_temp=3.25, autumn_temp=17.5, cloud=(4.0, 6.0)):
    return [
        gen(WINTER, 900.0),
        gen(AUTUMN, 700.0),
        weather(WINTER, "평균기온", winter_temp),
        weather(AUTUMN, "평균기온", autumn_temp),
        weather(WINTER, "평균전운량", cloud[0], "할"),
        weather(AUTUMN, "평균전운량", cloud[1], "할"),
    ]


def test_hotter_lower_period_gets_heat_estimate_with_values_from_results():
    text = interpret("2099년 겨울보다 가을이 덜 나온 이유는?", calls())
    assert text.startswith("추정:")
    assert "2099년 9월 1일~2099년 10월 31일의 발전량이" in text
    assert "17.5°C" in text and "3.2°C" in text  # 표시 자릿수(1자리)로 옮김
    assert "변환 성능이 떨어지는 경향" in text
    assert "구름이 많았" in text
    assert "원인을 판정할 수는 없습니다" in text
    assert len(text) <= MAX_CHARS


def test_lower_period_that_is_not_hotter_does_not_blame_heat():
    text = interpret("왜 가을이 낮지?", calls(winter_temp=20.0, autumn_temp=10.0, cloud=(5.0, 5.0)))
    assert "고온 효율 저하로는 설명되지 않습니다" in text
    assert "변환 성능이 떨어지는 경향" not in text
    assert "구름" not in text  # 같으면 쓰지 않는다


@pytest.mark.parametrize(
    ("question", "items"),
    [
        ("겨울과 가을 발전량 비교", calls()),  # 이유를 묻지 않음
        ("원인은?", calls()[:2]),  # 기상 호출 없음
        ("원인은?", [gen(WINTER, 800.0), gen(AUTUMN, 800.0), *calls()[2:]]),  # 같은 값
    ],
)
def test_no_interpretation_when_not_asked_or_not_comparable(question, items):
    assert interpret(question, items) is None


def test_reason_calls_are_only_the_weather_calls_used_for_the_interpretation():
    other = weather(WINTER, "평균습도", 60.0, "%")  # 해석에 쓰지 않는 기상 호출
    items = [*calls(), other]
    assert reason_calls("원인은?", items) == frozenset({2, 3, 4, 5})
    assert reason_calls("겨울과 가을 발전량 비교", items) == frozenset()
