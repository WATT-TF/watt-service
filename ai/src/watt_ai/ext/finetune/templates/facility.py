"""설비 항목 템플릿: get_generation · get_capacity_factor · get_settlement · list_facilities · 복합 질의."""

from __future__ import annotations

from ..slots import SlotSampler
from .base import Filled, FilledWithAlternatives, call, template, tidy


def _period_args(p) -> dict:
    return {"start_date": p.start, "end_date": p.end}


# ── get_generation ─────────────────────────────────────────────────────
@template("gen_sum", "get_generation")
def _gen_sum(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.period(window=t.window)
    ending = s.choice(("발전량 합계 알려줘", "발전량 합계가 얼마야?", "총 발전량 좀 보여줘", "발전량 합산해줘"))
    return tidy(f"{p.text} {t.text} {ending}"), [call("get_generation", **_period_args(p), facility_ids=t.ids)]


@template("gen_kwh", "get_generation")
def _gen_kwh(s: SlotSampler) -> Filled:
    t = s.target(allow_all=False)
    p = s.period(window=t.window)
    text = s.choice((f"{t.text}, {p.text}에 몇 kWh 생산했어?", f"{p.text} 동안 {t.text} 생산량을 kWh로 알려줘"))
    return tidy(text), [call("get_generation", **_period_args(p), facility_ids=t.ids)]


@template("gen_daily_avg", "get_generation")
def _gen_daily_avg(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.period(span="multi", window=t.window)
    ending = s.choice(("하루 평균 발전량은?", "일평균 발전량 계산해줘", "하루에 평균 몇 kWh씩 나왔어?"))
    return tidy(f"{p.text} {t.text} {ending}"), [call("get_generation", **_period_args(p), facility_ids=t.ids)]


@template("gen_top_facility", "get_generation")
def _gen_top_facility(s: SlotSampler) -> Filled:
    t = s.group() if s.rng.random() < 0.4 else s.everything()
    p = s.period()
    scope = f"{t.text} 중" if t.text else ""
    ending = s.choice(
        ("발전량 1위 설비는 어디야?", "발전량이 제일 많은 곳 순서대로 보여줘", "설비별 발전량 순위 매겨줘")
    )
    return tidy(f"{p.text} {scope} {ending}"), [call("get_generation", **_period_args(p), facility_ids=t.ids)]


@template("gen_compare_two", "get_generation")
def _gen_compare_two(s: SlotSampler) -> Filled:
    a, b = s.facilities(2)
    p = s.period()
    text = s.choice(
        (f"{p.text} {a.text}하고 {b.text} 발전량 비교해줘", f"{a.text} 대 {b.text}, {p.text} 발전량 나란히 보여줘")
    )
    return tidy(text), [call("get_generation", **_period_args(p), facility_ids=a.ids + b.ids)]


@template("gen_raw_basis", "get_generation")
def _gen_raw_basis(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.period(window=t.window)
    ending = s.choice(("발전량을 단위 보정 전 원본 값과 같이 보여줘", "보정 안 한 원본 발전량도 함께 확인하고 싶어"))
    return tidy(f"{p.text} {t.text} {ending}"), [
        call("get_generation", **_period_args(p), facility_ids=t.ids, value_basis="원본")
    ]


@template("gen_report", "get_generation")
def _gen_report(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.period(window=t.window)
    ending = s.choice(("발전 실적 정리해줘", "생산 전력량 요약 부탁해"))
    return tidy(f"{t.text} {p.text} {ending}"), [call("get_generation", **_period_args(p), facility_ids=t.ids)]


# ── get_capacity_factor ────────────────────────────────────────────────
@template("cf_avg", "get_capacity_factor")
def _cf_avg(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.period(window=t.window)
    ending = s.choice(("평균 이용률 알려줘", "이용률은 몇 %야?", "설비 이용률 평균 보여줘"))
    return tidy(f"{p.text} {t.text} {ending}"), [call("get_capacity_factor", **_period_args(p), facility_ids=t.ids)]


@template("cf_rank", "get_capacity_factor")
def _cf_rank(s: SlotSampler) -> Filled:
    t = s.group() if s.rng.random() < 0.4 else s.everything()
    p = s.period()
    scope = f"{t.text} 중에서" if t.text else ""
    ending = s.choice(("이용률이 제일 높은 설비는?", "이용률 순위 보여줘"))
    return tidy(f"{p.text} {scope} {ending}"), [call("get_capacity_factor", **_period_args(p), facility_ids=t.ids)]


@template("cf_per_mj", "get_capacity_factor")
def _cf_per_mj(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.period(window=t.window)
    if s.rng.random() < 0.5:
        metric, phrase = "kwh_per_mj", s.choice(("일사량 1MJ당 발전량(kWh/MJ)", "일사량 대비 발전 효율(kWh/MJ)"))
    else:
        metric, phrase = "kwh_per_kw_mj", s.choice(("용량 1kW당 일사 효율(kWh/kW/MJ)", "kW당 일사량 대비 효율"))
    return tidy(f"{p.text} {t.text} {phrase} 계산해줘"), [
        call("get_capacity_factor", **_period_args(p), facility_ids=t.ids, metric=metric)
    ]


@template("cf_compare_two", "get_capacity_factor")
def _cf_compare_two(s: SlotSampler) -> Filled:
    a, b = s.facilities(2)
    p = s.period()
    return tidy(f"{a.text}하고 {b.text}의 {p.text} 이용률 비교"), [
        call("get_capacity_factor", **_period_args(p), facility_ids=a.ids + b.ids)
    ]


# ── get_settlement ─────────────────────────────────────────────────────
@template("st_sum", "get_settlement")
def _st_sum(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.period(window=t.window)
    ending = s.choice(("추정 정산액 알려줘", "추정 정산액 합계는?", "정산 추정치 계산해줘"))
    return tidy(f"{p.text} {t.text} {ending}"), [call("get_settlement", **_period_args(p), facility_ids=t.ids)]


@template("st_revenue", "get_settlement")
def _st_revenue(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.period(window=t.window)
    text = s.choice(
        (f"{p.text} {t.text} 발전량에 SMP 곱해서 번 돈 대략 얼마야?", f"{t.text} {p.text} 예상 수익(SMP 기준) 뽑아줘")
    )
    return tidy(text), [call("get_settlement", **_period_args(p), facility_ids=t.ids)]


@template("st_day", "get_settlement")
def _st_day(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.period(span="day", window=t.window)
    return tidy(f"{p.text} 하루 {t.text} 예상 정산 금액은?"), [
        call("get_settlement", **_period_args(p), facility_ids=t.ids)
    ]


# ── list_facilities ────────────────────────────────────────────────────
_LF_SUBJECT = ("태양광 설비", "발전 설비", "설비", "태양광 발전소", "운영 중인 설비")
_LF_ASK = ("목록 보여줘", "뭐가 있어?", "전부 알려줘", "현황 정리해줘", "리스트 줘", "어떤 게 있는지 알려줘")
_LF_DETAIL = ("", "용량까지 같이", "데이터 기간도 포함해서", "본부·설치유형별로")


@template("lf_all", "list_facilities")
def _lf_all(s: SlotSampler) -> Filled:
    return tidy(f"{s.choice(_LF_SUBJECT)} {s.choice(_LF_DETAIL)} {s.choice(_LF_ASK)}"), [call("list_facilities")]


@template("lf_hq", "list_facilities")
def _lf_hq(s: SlotSampler) -> Filled:
    text, hq = s.headquarters()
    return tidy(f"{text} 소속 {s.choice(_LF_SUBJECT)} {s.choice(_LF_DETAIL)} {s.choice(_LF_ASK)}"), [
        call("list_facilities", headquarters=hq)
    ]


@template("lf_since", "list_facilities", feature="facility_single_info")
def _lf_since(s: SlotSampler) -> FilledWithAlternatives:
    """설비 하나의 정보: 전체 목록(학습 목표)과 그 설비 본부로 좁힌 목록 모두 답을 담으므로 둘 다 인정한다."""
    t = s.facility()
    (hq,) = {f.headquarters for f in s.vocab.facilities if f.facility_id in t.ids}
    text = s.choice(
        (
            f"{t.text} 데이터는 언제부터 있어?",
            f"{t.text} 설비 용량이랑 데이터 시작일 알려줘",
            f"{t.text} 설치유형하고 소속 본부가 뭐야?",
            f"{t.text} 데이터 기간 확인해줘",
        )
    )
    return text, [call("list_facilities")], [[call("list_facilities", headquarters=hq)]]


@template("lf_one_profile", "list_facilities", train_only=True, feature="facility_single_info")
def _lf_one_profile(s: SlotSampler) -> FilledWithAlternatives:
    """설비 하나의 용량·시작일·유형 → list_facilities(선언된 인자만). `lf_since`(홀드아웃)과 같은 기능, 다른 문구."""
    t = s.facility()
    (hq,) = {f.headquarters for f in s.vocab.facilities if f.facility_id in t.ids}
    text = s.choice(
        (
            f"{t.text} 용량이 몇 kW야?",
            f"{t.text}는 지상형이야 수상형이야?",
            f"{t.text} 첫 데이터가 찍힌 날짜는?",
            f"{t.text} 기본 제원 좀 볼게",
        )
    )
    return text, [call("list_facilities")], [[call("list_facilities", headquarters=hq)]]


# ── 복합 질의 ───────────────────────────────────────────────────────────
@template("mix_gen_settle", "mixed")
def _mix_gen_settle(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.period(window=t.window)
    args = {**_period_args(p), "facility_ids": t.ids}
    return tidy(f"{p.text} {t.text} 발전량하고 추정 정산액 같이 알려줘"), [
        call("get_generation", **args),
        call("get_settlement", **args),
    ]


@template("mix_gen_weather", "mixed")
def _mix_gen_weather(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.period(span="multi", window=t.window)
    return tidy(f"{p.text} {t.text} 발전량과 같은 기간 일사량 합계를 나란히 보여줘"), [
        call("get_generation", **_period_args(p), facility_ids=t.ids),
        call("get_weather", metric="일사량", aggregation="sum", **_period_args(p)),
    ]


@template("mix_cf_smp", "mixed")
def _mix_cf_smp(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.period(window=t.window)
    return tidy(f"{p.text} {t.text} 평균 이용률, 그리고 그 기간 주간평균 SMP도"), [
        call("get_capacity_factor", **_period_args(p), facility_ids=t.ids),
        call("get_smp", kind="주간평균", **_period_args(p)),
    ]


@template("mix_two_periods", "mixed")
def _mix_two_periods(s: SlotSampler) -> Filled:
    t = s.target()
    p1, p2 = s.period(window=t.window), s.period(window=t.window)
    if (p1.start, p1.end) == (p2.start, p2.end):
        p2 = s.period(window=t.window)
    return tidy(f"{t.text} 발전량을 {p1.text}하고 {p2.text} 두 기간으로 비교해줘"), [
        call("get_generation", **_period_args(p1), facility_ids=t.ids),
        call("get_generation", **_period_args(p2), facility_ids=t.ids),
    ]
