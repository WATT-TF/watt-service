"""날짜·월 단위 템플릿: get_daily_ranking · get_monthly_series · get_conditional_summary."""

from __future__ import annotations

from .. import lexicon
from ..slots import SlotSampler, Target
from .base import Filled, call, template, tidy

_N_CHOICES = (1, 3, 5, 7)


def _period_args(p) -> dict:
    return {"start_date": p.start, "end_date": p.end}


def _metric(s: SlotSampler, facility_rate: float = 0.6) -> tuple[str, str, Target | None]:
    """(지표, 표현, 대상). 설비 지표면 대상을 고르고, 기상·SMP면 대상 없음."""
    if s.rng.random() < facility_rate:
        metric = s.choice(tuple(lexicon.FACILITY_METRIC))
        return metric, s.choice(lexicon.FACILITY_METRIC[metric]), s.target()
    metric = s.choice(tuple(lexicon.SHARED_METRIC))
    return metric, s.choice(lexicon.SHARED_METRIC[metric]), None


def _condition(s: SlotSampler) -> tuple[dict, str]:
    metric = s.choice(tuple(lexicon.CONDITION))
    word, unit, thresholds = lexicon.CONDITION[metric]
    operator = s.choice(tuple(lexicon.OPERATOR))
    threshold = s.number(thresholds)
    phrase = f"{word} {threshold}{unit} {s.choice(lexicon.OPERATOR[operator])}인"
    return {"condition_metric": metric, "operator": operator, "threshold": threshold}, phrase


# ── get_daily_ranking ──────────────────────────────────────────────────
@template("rk_top", "get_daily_ranking")
def _rk_top(s: SlotSampler) -> Filled:
    metric, phrase, t = _metric(s)
    p = s.period(span="multi", window=t.window if t else None)
    n = s.number(_N_CHOICES[1:])
    scope = t.text if t else ""
    text = s.choice((f"{p.text} {scope} {phrase} 상위 {n}일", f"{p.text} {scope} {phrase} 기준 높은 날 {n}개 뽑아줘"))
    return tidy(text), [
        call("get_daily_ranking", metric=metric, **_period_args(p), facility_ids=t.ids if t else None, n=n)
    ]


@template("rk_bottom", "get_daily_ranking")
def _rk_bottom(s: SlotSampler) -> Filled:
    metric, phrase, t = _metric(s)
    p = s.period(span="multi", window=t.window if t else None)
    n = s.number(_N_CHOICES[1:])
    scope = t.text if t else ""
    text = s.choice((f"{p.text} {scope} {phrase} 하위 {n}일", f"{p.text} {scope} {phrase} 낮은 날 {n}개"))
    return tidy(text), [
        call(
            "get_daily_ranking",
            metric=metric,
            **_period_args(p),
            facility_ids=t.ids if t else None,
            order="bottom",
            n=n,
        )
    ]


@template("rk_best_day", "get_daily_ranking")
def _rk_best_day(s: SlotSampler) -> Filled:
    metric, phrase, t = _metric(s)
    p = s.period(span="multi", window=t.window if t else None)
    best = s.rng.random() < 0.6
    word = (
        s.choice(("최고였던 하루", "제일 높게 나온 날 하나"))
        if best
        else s.choice(("최저였던 하루", "가장 낮게 나온 날"))
    )
    scope = t.text if t else ""
    return tidy(f"{p.text} {scope} {phrase} {word} 알려줘"), [
        call(
            "get_daily_ranking",
            metric=metric,
            **_period_args(p),
            facility_ids=t.ids if t else None,
            order=None if best else "bottom",
            n=1,
        )
    ]


@template("rk_conditional", "get_daily_ranking", feature="ranking_with_condition")
def _rk_conditional(s: SlotSampler) -> Filled:
    metric, phrase, t = _metric(s, facility_rate=0.8)
    condition, cond_text = _condition(s)
    p = s.period(span="months", window=t.window if t else None)
    n = s.number(_N_CHOICES[1:])
    scope = t.text if t else ""
    return tidy(f"{p.text} {cond_text} 날 중에서 {scope} {phrase} 상위 {n}일"), [
        call(
            "get_daily_ranking",
            metric=metric,
            **_period_args(p),
            facility_ids=t.ids if t else None,
            n=n,
            **condition,
        )
    ]


@template("rk_conditional_order", "get_daily_ranking", train_only=True, feature="ranking_with_condition")
def _rk_conditional_order(s: SlotSampler) -> Filled:
    """조건 + 상위·하위 N일. `rk_conditional`(홀드아웃)과 같은 기능 조합을 다른 문구·하위 순위까지 넣어 학습에 둔다."""
    metric, phrase, t = _metric(s, facility_rate=0.8)
    condition, cond_text = _condition(s)
    p = s.period(span="months", window=t.window if t else None)
    n = s.number(_N_CHOICES[1:])
    bottom = s.rng.random() < 0.4
    scope = t.text if t else ""
    if bottom:
        text = s.choice(
            (
                f"{cond_text} 날로 한정하면 {p.text} {scope} {phrase} 낮은 순 {n}일은?",
                f"{p.text} {scope} {phrase}, {cond_text} 날만 보고 바닥 {n}일 뽑아줘",
            )
        )
    else:
        text = s.choice(
            (
                f"{cond_text} 날로 한정하면 {p.text} {scope} {phrase} 높은 순 {n}일은?",
                f"{p.text} {scope} {phrase}, {cond_text} 날만 보고 꼭대기 {n}일 뽑아줘",
            )
        )
    return tidy(text), [
        call(
            "get_daily_ranking",
            metric=metric,
            **_period_args(p),
            facility_ids=t.ids if t else None,
            order="bottom" if bottom else None,
            n=n,
            **condition,
        )
    ]


# ── get_monthly_series ─────────────────────────────────────────────────
_MONTHLY_FACILITY = ("발전량", "이용률", "추정정산액")


@template("mo_series", "get_monthly_series")
def _mo_series(s: SlotSampler) -> Filled:
    metric = s.choice(_MONTHLY_FACILITY)
    t = s.target()
    p = s.period(span="months", window=t.window)
    phrase = s.choice(lexicon.FACILITY_METRIC[metric])
    text = s.choice((f"{p.text} {t.text} 월별 {phrase} 보여줘", f"{t.text} {phrase} 월별 추이, {p.text}"))
    return tidy(text), [call("get_monthly_series", metric=metric, **_period_args(p), facility_ids=t.ids)]


@template("mo_best_month", "get_monthly_series")
def _mo_best_month(s: SlotSampler) -> Filled:
    metric = s.choice(_MONTHLY_FACILITY)
    t = s.target()
    p = s.period(span="months", window=t.window)
    phrase = s.choice(lexicon.FACILITY_METRIC[metric])
    return tidy(f"{p.text} {t.text} {phrase} 기준 최고 달과 최저 달"), [
        call("get_monthly_series", metric=metric, **_period_args(p), facility_ids=t.ids)
    ]


@template("mo_weather", "get_monthly_series")
def _mo_weather(s: SlotSampler) -> Filled:
    metric, aggregation, phrase = s.choice(lexicon.MONTHLY_WEATHER)
    p = s.period(span="months")
    text = s.choice((f"{p.text} 월별 {phrase}", f"{phrase}, 달마다 나눠서 보여줘 ({p.text})"))
    return tidy(text), [call("get_monthly_series", metric=metric, **_period_args(p), aggregation=aggregation)]


# ── get_conditional_summary ────────────────────────────────────────────
@template("cd_basic", "get_conditional_summary")
def _cd_basic(s: SlotSampler) -> Filled:
    target_metric, aggregation, phrase = s.choice(lexicon.CONDITIONAL_TARGET)
    condition, cond_text = _condition(s)
    facility_target = target_metric in lexicon.FACILITY_METRIC
    t = s.target() if facility_target else None
    p = s.period(span="months", window=t.window if t else None)
    scope = t.text if t else ""
    return tidy(f"{p.text} {cond_text} 날만 놓고 {scope} {phrase}"), [
        call(
            "get_conditional_summary",
            target_metric=target_metric,
            aggregation=aggregation,
            **condition,
            **_period_args(p),
            facility_ids=t.ids if t else None,
        )
    ]


@template("cd_rainy", "get_conditional_summary")
def _cd_rainy(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.period(span="months", window=t.window)
    threshold = s.number(lexicon.CONDITION["강수량"][2])
    target_metric, aggregation, phrase = s.choice(lexicon.CONDITIONAL_TARGET[:3])
    return tidy(f"{p.text} 비가 {threshold}mm 넘게 온 날 {t.text} {phrase}"), [
        call(
            "get_conditional_summary",
            target_metric=target_metric,
            aggregation=aggregation,
            condition_metric="강수량",
            operator=">",
            threshold=threshold,
            **_period_args(p),
            facility_ids=t.ids,
        )
    ]


@template("cd_sunny", "get_conditional_summary")
def _cd_sunny(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.period(span="months", window=t.window)
    threshold = s.number(lexicon.CONDITION["일사량"][2])
    return tidy(f"{p.text} 중 일사량이 {threshold}MJ/m² 이상으로 맑았던 날의 {t.text} 평균 이용률"), [
        call(
            "get_conditional_summary",
            target_metric="이용률",
            aggregation="mean",
            condition_metric="일사량",
            operator=">=",
            threshold=threshold,
            **_period_args(p),
            facility_ids=t.ids,
        )
    ]
