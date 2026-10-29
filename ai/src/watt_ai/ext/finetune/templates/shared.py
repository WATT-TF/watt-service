"""설비와 무관한 항목 템플릿: get_weather · get_smp. 설비를 말해도 정답 인자에는 설비가 없다."""

from __future__ import annotations

from .. import lexicon
from ..slots import SlotSampler
from .base import Filled, call, template, tidy


def _period_args(p) -> dict:
    return {"start_date": p.start, "end_date": p.end}


_EXTREME = tuple(row for row in lexicon.WEATHER if row[1] in ("max", "min"))


# ── get_weather ────────────────────────────────────────────────────────
@template("wx_basic", "get_weather")
def _wx_basic(s: SlotSampler) -> Filled:
    metric, aggregation, phrase = s.choice(lexicon.WEATHER)
    p = s.period(span="multi")
    ending = s.choice(("알려줘", "얼마였어?", "확인해줘"))
    return tidy(f"{p.text} 보령 {phrase} {ending}"), [
        call("get_weather", metric=metric, aggregation=aggregation, **_period_args(p))
    ]


@template("wx_asos", "get_weather")
def _wx_asos(s: SlotSampler) -> Filled:
    metric, aggregation, phrase = s.choice(lexicon.WEATHER)
    p = s.period(span="multi")
    return tidy(f"ASOS 관측 기준 {p.text} {phrase} 값"), [
        call("get_weather", metric=metric, aggregation=aggregation, **_period_args(p))
    ]


@template("wx_extreme_when", "get_weather")
def _wx_extreme_when(s: SlotSampler) -> Filled:
    metric, aggregation, phrase = s.choice(_EXTREME)
    p = s.period(span="multi")
    return tidy(f"{p.text} 중 {phrase}, 날짜하고 값 같이"), [
        call("get_weather", metric=metric, aggregation=aggregation, **_period_args(p))
    ]


@template("wx_near_facility", "get_weather")
def _wx_near_facility(s: SlotSampler) -> Filled:
    metric, aggregation, phrase = s.choice(lexicon.WEATHER)
    t = s.facility()
    p = s.period(span="multi", window=t.window)
    return tidy(f"{t.text} 있는 지역의 {p.text} {phrase}"), [
        call("get_weather", metric=metric, aggregation=aggregation, **_period_args(p))
    ]


@template("wx_single_day", "get_weather")
def _wx_single_day(s: SlotSampler) -> Filled:
    metric = s.choice(("일사량", "강수량", "평균기온", "일조시간", "평균습도"))
    p = s.period(span="day")
    word = s.choice(lexicon.SHARED_METRIC[metric])
    return tidy(f"{p.text} 보령 {word} 몇이었어?"), [
        call("get_weather", metric=metric, aggregation="mean", **_period_args(p))
    ]


# ── get_smp ────────────────────────────────────────────────────────────
@template("smp_avg", "get_smp")
def _smp_avg(s: SlotSampler) -> Filled:
    kind = s.choice(tuple(lexicon.SMP_KIND))
    p = s.period()
    phrase = s.choice(lexicon.SMP_KIND[kind])
    ending = s.choice(("평균 알려줘", "평균은 얼마야?", "평균값 보여줘"))
    return tidy(f"{p.text} {phrase} {ending}"), [call("get_smp", kind=kind, **_period_args(p))]


@template("smp_peak", "get_smp", feature="smp_extreme_day")
def _smp_peak(s: SlotSampler) -> Filled:
    kind = s.choice(tuple(lexicon.SMP_KIND))
    p = s.period(span="multi")
    phrase = s.choice(lexicon.SMP_KIND[kind])
    ending = s.choice(("가장 비쌌던 날과 가장 쌌던 날", "최고일·최저일 알려줘"))
    return tidy(f"{p.text} {phrase} {ending}"), [call("get_smp", kind=kind, **_period_args(p))]


@template("smp_price_level", "get_smp")
def _smp_price_level(s: SlotSampler) -> Filled:
    kind = s.choice(tuple(lexicon.SMP_KIND))
    p = s.period()
    phrase = s.choice(lexicon.SMP_KIND[kind])
    return tidy(f"육지 {phrase}, {p.text} 수준이 어땠는지 원/kWh로"), [call("get_smp", kind=kind, **_period_args(p))]


@template("smp_extreme_dates", "get_smp", train_only=True, feature="smp_extreme_day")
def _smp_extreme_dates(s: SlotSampler) -> Filled:
    """한 종류 SMP의 기간 중 최고일·최저일 → get_smp 1회. 높고 낮은 날은 `kind`가 아니라 결과의 최고·최저일이다
    (`smp_peak`(홀드아웃)과 같은 기능, 다른 문구)."""
    kind = s.choice(tuple(lexicon.SMP_KIND))
    p = s.period(span="multi")
    phrase = s.choice(lexicon.SMP_KIND[kind])
    text = s.choice(
        (
            f"{phrase} 기준으로 {p.text} 동안 제일 높게 나온 날짜랑 제일 낮게 나온 날짜",
            f"{p.text} {phrase}는 언제 꼭짓점을 찍고 언제 바닥이었어?",
            f"{phrase}, {p.text} 안에서 정점인 날·저점인 날 각각 짚어줘",
        )
    )
    return tidy(text), [call("get_smp", kind=kind, **_period_args(p))]
