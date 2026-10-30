"""개수 표현("N기") 질의 템플릿. 설비 ID를 받는 도구마다 세 종류를 둔다.

- `cnt_<도구>`      학습 전용: 개수 표현이 있으면 그 개수의 설비 ID를 나열한다(`counts.py` 집합).
- `cnt_<도구>_alt`  개수 표현 평가 세트 전용: 학습에 없는 문구 틀·끝말(템플릿 홀드아웃).
- `cnt_<도구>_ctl`  개수 표현 평가 세트 전용 대조군: 같은 도구·문구로 개수 표현만 빼고 본부 이름(또는 전체 생략)을 쓴다.

세 종류 모두 그룹 `count_expr`이라 기본 학습 분포와 기본 평가(eval.jsonl)에는 섞이지 않는다. 학습 비율은 `generate`의 `count_ratio`가 정한다.
새 도구 = `_BUILDERS`에 빌더 1개.
"""

from __future__ import annotations

from collections.abc import Callable

from .. import lexicon
from ..counts import count_sets
from ..slots import SlotSampler, Target
from .base import Call, Filled, call, template, tidy
from .daily import _condition

COUNT_GROUP = "count_expr"
ROLE_SEEN, ROLE_UNSEEN, ROLE_CONTROL = "seen", "unseen", "control"
COUNT_ROLES: dict[str, str] = {}  # 템플릿 ID → 평가 세트에서의 역할

_MONTHLY_FACILITY = ("발전량", "이용률", "추정정산액")
_FRAMES = {
    ROLE_SEEN: ("{p} {t} {ask}", "{t}, {p} {ask}"),
    ROLE_CONTROL: ("{p} {t} {ask}", "{t}, {p} {ask}"),
    ROLE_UNSEEN: ("{t} 기준으로 {p} {ask}", "{p} 동안 {t}의 {ask}", "{t}, {p} 기준 {ask}"),
}

# 빌더: (샘플러, 학습에 있는 문구인지) → (기간 표현, 질의 끝말, 설비 ID 목록 → 정답 호출)
Built = tuple[str, str, Callable[[list[str] | None], Call]]


def _period(s: SlotSampler, span: str = "any"):
    p = s.period(span=span)
    return p, {"start_date": p.start, "end_date": p.end}


def _generation(s: SlotSampler, seen: bool) -> Built:
    p, args = _period(s)
    ask = s.choice(
        ("발전량 합계 알려줘", "총 발전량 좀 보여줘", "몇 kWh 생산했어?")
        if seen
        else ("생산한 전력량은 얼마야?", "발전 실적 정리해줘", "발전량 합산해줘")
    )
    return p.text, ask, lambda ids: call("get_generation", **args, facility_ids=ids)


def _capacity_factor(s: SlotSampler, seen: bool) -> Built:
    p, args = _period(s)
    ask = s.choice(
        ("평균 이용률 알려줘", "이용률은 몇 %야?") if seen else ("이용률 수치 확인하고 싶어", "설비 이용률 평균은?")
    )
    return p.text, ask, lambda ids: call("get_capacity_factor", **args, facility_ids=ids)


def _settlement(s: SlotSampler, seen: bool) -> Built:
    p, args = _period(s)
    ask = s.choice(
        ("추정 정산액 알려줘", "정산 추정치 계산해줘") if seen else ("예상 정산 금액은?", "추정 정산액 합계는?")
    )
    return p.text, ask, lambda ids: call("get_settlement", **args, facility_ids=ids)


def _daily_ranking(s: SlotSampler, seen: bool) -> Built:
    p, args = _period(s, "multi")
    metric = s.choice(tuple(lexicon.FACILITY_METRIC))
    phrase = s.choice(lexicon.FACILITY_METRIC[metric])
    n = s.number((3, 5, 7))
    bottom = s.rng.random() < 0.4
    if seen:
        ask = f"{phrase} {'하위' if bottom else '상위'} {n}일"
    else:
        ask = f"{phrase} {'낮은' if bottom else '높은'} 날 {n}개 뽑아줘"
    return (
        p.text,
        ask,
        lambda ids: call(
            "get_daily_ranking", metric=metric, **args, facility_ids=ids, order="bottom" if bottom else None, n=n
        ),
    )


def _monthly_series(s: SlotSampler, seen: bool) -> Built:
    p, args = _period(s, "months")
    metric = s.choice(_MONTHLY_FACILITY)
    phrase = s.choice(lexicon.FACILITY_METRIC[metric])
    ask = f"월별 {phrase} 보여줘" if seen else f"{phrase} 월별 추이"
    return p.text, ask, lambda ids: call("get_monthly_series", metric=metric, **args, facility_ids=ids)


def _conditional_summary(s: SlotSampler, seen: bool) -> Built:
    p, args = _period(s, "months")
    target_metric, aggregation, phrase = s.choice(
        tuple(item for item in lexicon.CONDITIONAL_TARGET if item[0] in lexicon.FACILITY_METRIC)
    )
    condition, cond_text = _condition(s)
    ask = f"{cond_text} 날만 놓고 {phrase}" if seen else f"{cond_text} 날의 {phrase}"
    return (
        p.text,
        ask,
        lambda ids: call(
            "get_conditional_summary",
            target_metric=target_metric,
            aggregation=aggregation,
            **condition,
            **args,
            facility_ids=ids,
        ),
    )


# 도구 → (템플릿 ID 약어, 빌더). 새 도구는 한 줄 추가
_BUILDERS: dict[str, tuple[str, Callable[[SlotSampler, bool], Built]]] = {
    "get_generation": ("gen", _generation),
    "get_capacity_factor": ("cf", _capacity_factor),
    "get_settlement": ("st", _settlement),
    "get_daily_ranking": ("rk", _daily_ranking),
    "get_monthly_series": ("mo", _monthly_series),
    "get_conditional_summary": ("cd", _conditional_summary),
}


def counted_target(s: SlotSampler) -> Target:
    """개수 표현 대상: 설비 ID를 나열한다. 집합과 표현은 마스터에서 계산한다."""
    item = s.choice(count_sets(s.vocab))
    return Target(s.choice(item.phrases()), list(item.ids))


def uncounted_target(s: SlotSampler) -> Target:
    """대조군 대상: 개수 표현 없이 본부 이름(70%) 또는 전체 생략."""
    if s.rng.random() < 0.7:
        text, hq = s.headquarters()
        return Target(s.choice((text, f"{text} 전체")), [hq])
    return s.everything()


def _register(tool: str, abbr: str, build, role: str) -> None:
    seen = role == ROLE_SEEN
    suffix = {ROLE_SEEN: "", ROLE_UNSEEN: "_alt", ROLE_CONTROL: "_ctl"}[role]
    template_id = f"cnt_{abbr}{suffix}"
    COUNT_ROLES[template_id] = role

    def fill(s: SlotSampler) -> Filled:
        t = counted_target(s) if role != ROLE_CONTROL else uncounted_target(s)
        p_text, ask, make = build(s, seen or role == ROLE_CONTROL)
        frame = s.choice(_FRAMES[role])
        return tidy(frame.format(p=p_text, t=t.text, ask=ask)), [make(t.ids)]

    feature = "" if role == ROLE_CONTROL else f"count_expression:{tool}"
    template(template_id, COUNT_GROUP, train_only=role == ROLE_SEEN, eval_only=role != ROLE_SEEN, feature=feature)(fill)


for _tool, (_abbr, _build) in _BUILDERS.items():
    for _role in (ROLE_SEEN, ROLE_UNSEEN, ROLE_CONTROL):
        _register(_tool, _abbr, _build, _role)
