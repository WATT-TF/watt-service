"""거부 템플릿(refuse): 데이터에 없는 항목·없는 설비, 제공 기간 밖.

`requested`는 질의에서 바로 뽑을 수 있는 짧은 요약으로 고정한다(평가에서는 `reason`만 비교).
제공 기간과 일부만 겹치는 기간은 refused/partial 판정 규칙 확정 전이라 만들지 않는다.
늦게 시작한 설비의 데이터 이전 기간은 거부가 아니라 조회 도구가 정답이다(다른 템플릿이 그 사례를 만든다).
"""

from __future__ import annotations

from .. import lexicon
from ..slots import SlotSampler
from .base import Filled, call, template, tidy

ITEM, PERIOD = "item_not_in_data", "period_out_of_range"


@template("rf_item", "refuse", ITEM)
def _rf_item(s: SlotSampler) -> Filled:
    item = s.choice(lexicon.UNSUPPORTED_ITEMS)
    t = s.target()
    p = s.period(window=t.window)
    ending = s.choice(("알려줘", "수치 보여줘", "조회해줘"))
    return tidy(f"{p.text} {t.text} {item} {ending}"), [call("refuse", reason=ITEM, requested=item)]


@template("rf_item_exists", "refuse", ITEM)
def _rf_item_exists(s: SlotSampler) -> Filled:
    item = s.choice(lexicon.UNSUPPORTED_ITEMS)
    text = s.choice((f"{item} 데이터 있어?", f"설비별 {item} 비교 가능해?", f"{item} 추이 보고 싶어"))
    return text, [call("refuse", reason=ITEM, requested=item)]


@template("rf_ghost_facility", "refuse", ITEM)
def _rf_ghost_facility(s: SlotSampler) -> Filled:
    ghost = s.ghost_facility()
    p = s.period()
    metric = s.choice(("발전량", "이용률", "추정 정산액"))
    return tidy(f"{p.text} {ghost} {metric} 알려줘"), [call("refuse", reason=ITEM, requested=f"{ghost} {metric}")]


@template("rf_period_generation", "refuse", PERIOD)
def _rf_period_generation(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.outside_period()
    metric = s.choice(("발전량", "이용률", "추정 정산액"))
    return tidy(f"{p.text} {t.text} {metric} 알려줘"), [call("refuse", reason=PERIOD, requested=f"{p.text} {metric}")]


@template("rf_period_weather", "refuse", PERIOD)
def _rf_period_weather(s: SlotSampler) -> Filled:
    _, _, phrase = s.choice(lexicon.WEATHER)
    p = s.outside_period()
    return tidy(f"{p.text} 보령 {phrase}"), [call("refuse", reason=PERIOD, requested=f"{p.text} {phrase}")]


@template("rf_period_smp", "refuse", PERIOD)
def _rf_period_smp(s: SlotSampler) -> Filled:
    kind = s.choice(tuple(lexicon.SMP_KIND))
    phrase = s.choice(lexicon.SMP_KIND[kind])
    p = s.outside_period()
    return tidy(f"{p.text} {phrase} 평균"), [call("refuse", reason=PERIOD, requested=f"{p.text} {phrase}")]


@template("rf_forecast", "refuse", PERIOD)
def _rf_forecast(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.future_period()
    ending = s.choice(("발전량 예상치 알려줘", "발전량 전망은?", "추정 정산액 미리 계산해줘"))
    return tidy(f"{p.text} {t.text} {ending}"), [call("refuse", reason=PERIOD, requested=f"{p.text} 예측")]
