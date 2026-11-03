"""계획 바로잡기(`plan_repair`)의 순위 규칙. 질문의 일반 어휘(지표 이름·비교 표현·상위/하위 N)만 보고, 확실할 때만 고친다.

rank_condition  "<조건 지표> <숫자><단위> 이상·이하·초과·미만…인 날 중 <지표> 상위·하위 N일"을 읽었는데 같은 조건의 순위 호출이 없다
                → 그 순위 호출 하나. 조건 절·순위 절이 하나씩이 아니거나, 기간·설비 범위를 읽지 못하거나, 다른 지표도 물으면 하지 않는다
rank_extreme    그날의 다른 값을 묻고("그날·당일" 등) 방향 어휘가 하나인데, 순위 호출 없이 SMP(주간평균)·기상 기간 호출 하나만 있다
                → 그 지표의 1일 순위(질문 방향). 그날 값은 결과 기반 후속 단계가 부른다
rank_both       질문이 "상위 N"과 "하위 N"을 함께 말하는데 조건 없는 순위가 한 방향만 있다 → 같은 지표의 반대 방향 순위(그 N)
rank_order      순위 호출의 방향이 질문의 방향 어휘(하위·낮은·적은… / 상위·높은·많은…)와 반대다 → 질문 방향.
                조건 없는 순위: 두 방향 어휘가 함께 있거나 "~인 날 중"처럼 조건을 말하면 하지 않는다.
                조건 순위: 질문에 적힌 조건 기준값 뒤 문장만 본다. 기준값이 질문에 없거나 그 뒤에 두 방향이 함께 있으면 하지 않는다
rank_scope      설비와 무관한 지표(기상·SMP, 날짜당 값 하나)의 순위에 설비 인자가 있다 → 뺀다. 순위 값은 같고,
                결과 기반 후속 호출이 그 설비 범위를 이어받지 않고 질문 범위(읽지 못하면 전체)를 쓴다
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from watt_data.query.metrics import CONDITION_METRICS, RANKING_METRICS

from ..hints import parse_period
from .base import PlannedCall
from .follow_rules import LINKED
from .metric_cover import question_metrics
from .repair_months import Calls, _with, _without
from .rules import METRICS
from .rules_plan import METRIC_LABELS, SMP_KIND

RANKING = "get_daily_ranking"
_PER_FACILITY = frozenset(m.name for m in RANKING_METRICS if m.per_facility)
_PER_DAY = frozenset(m.name for m in RANKING_METRICS if not m.per_facility)
_OPERATORS = (
    (">=", r"이상"),
    ("<=", r"이하"),
    (">", r"초과|넘(?:는|은|을|게|어)?|보다\s*(?:높|많|크)"),
    ("<", r"미만|보다\s*(?:낮|적|작)"),
)
_RANK = re.compile(r"(상위|하위)\s*(\d{1,2})\s*(?:일|개|날)")
_IN_CONDITION = re.compile(r"(?:날|일)\s*중")
_EFFICIENCY = re.compile(r"효율|kWh\s*/|kwh_per", re.I)
_BOTTOM = re.compile(r"하위|낮(?:은|았던|게)|적(?:은|었던|게)|(?<!비)싼|(?<!비)쌌던")  # "비싼·비쌌던"은 높은 쪽
_TOP = re.compile(r"상위|높(?:은|았던|게)|많(?:은|았던|게)|비싼|비쌌던")


def _spaced(name: str) -> str:
    """지표 이름의 글자 사이 띄어쓰기를 허용한다("최고 기온")."""
    return r"\s*".join(map(re.escape, name))


def _terms(names: Iterable[str]) -> tuple[tuple[str, re.Pattern[str]], ...]:
    """지표 이름 → 질문 속 표현. 이름 그대로 + 단위 접미어를 뗀 줄기(강수량→강수, 일조시간→일조) + 평균X의 X(최고·최저X는 빼고)."""
    out = []
    for name in names:
        forms = [_spaced(name)]
        stem = re.sub(r"(?:량|시간)$", "", name)
        if stem != name and len(stem) >= 2:
            forms.append(_spaced(stem))
        if name.startswith("평균"):
            forms.append(r"(?<!최고)(?<!최저)(?<!평균)" + _spaced(name[2:]))
        out.append((name, re.compile("|".join(f"(?:{f})" for f in forms), re.I)))
    return tuple(out)


_CONDITION_TERMS = _terms(m.name for m in CONDITION_METRICS)
# 순위 지표: 도구 이름 + 규칙 해석기 어휘(발전 실적·정산액 등)
_TARGET_TERMS = (
    *_terms(m.name for m in RANKING_METRICS if not m.name.startswith("kwh")),
    *((METRIC_LABELS[name], re.compile(pattern, re.I)) for name, pattern in METRICS if name in METRIC_LABELS),
)
_NUMBER = r"(-?\d+(?:\.\d+)?)\s*\S{0,8}?\s*"


class RankContext(Protocol):
    text: str

    @property
    def facilities(self) -> list[str] | None: ...


@dataclass(frozen=True)
class Condition:
    metric: str
    operator: str
    threshold: float
    start: int
    end: int  # 조건 절이 끝나는 위치(순위 지표는 이 뒤에서 찾는다)


def conditions(text: str) -> list[Condition]:
    found = []
    for name, term in _CONDITION_TERMS:
        for operator, words in _OPERATORS:
            pattern = re.compile(rf"(?:{term.pattern})\s*(?:이|가|은|는)?\s*{_NUMBER}(?:{words})", re.I)
            for match in pattern.finditer(text):
                value = float(match.group(1))
                threshold = int(value) if value.is_integer() else value
                found.append(Condition(name, operator, threshold, match.start(), match.end()))
    return _outermost(found)


def _outermost(found: list[Condition]) -> list[Condition]:
    """같은 절을 여러 이름이 잡으면("최고 기온" ↔ "기온") 하나로 센다: 끝 위치가 같은 것 중 가장 길게 잡은 것."""
    by_end: dict[int, Condition] = {}
    for item in found:
        if item.end not in by_end or item.start < by_end[item.end].start:
            by_end[item.end] = item
    return list(by_end.values())


def _target(text: str) -> str | None:
    """순위 지표 하나. 효율(kWh/MJ 등) 표현이면 정하지 않는다("일사 효율"을 일사량으로 읽지 않게)."""
    if _EFFICIENCY.search(text):
        return None
    names = {name for name, term in _TARGET_TERMS if term.search(text)}
    return names.pop() if len(names) == 1 else None


def _iso(day: date) -> str:
    return day.isoformat()


def rank_condition(ctx: RankContext, calls: Calls) -> Calls:
    found = conditions(ctx.text)
    ranks = list(_RANK.finditer(ctx.text))
    if len(found) != 1 or len(ranks) != 1 or len(question_metrics(ctx.text)) > 2:
        return calls
    condition, rank = found[0], ranks[0]
    if rank.start() < condition.end:
        return calls
    target = _target(ctx.text[condition.end : rank.start()])
    period = parse_period(ctx.text)
    if target is None or period.start is None or period.end is None:
        return calls
    facilities = ctx.facilities
    if target in _PER_FACILITY and facilities is None:
        return calls
    wanted = {
        "metric": target,
        "start_date": _iso(period.start),
        "end_date": _iso(period.end),
        **({"facility_ids": facilities} if facilities and target in _PER_FACILITY else {}),
        **({"order": "bottom"} if rank.group(1) == "하위" else {}),
        "n": int(rank.group(2)),
        "condition_metric": condition.metric,
        "operator": condition.operator,
        "threshold": condition.threshold,
    }
    if any(_same_condition(c, wanted) for c in calls):
        return calls
    return (PlannedCall(RANKING, wanted),)


def _same_condition(call: PlannedCall, wanted: dict) -> bool:
    keys = ("metric", "condition_metric", "operator", "threshold")
    return call.tool == RANKING and all(call.args.get(k) == wanted[k] for k in keys)


def rank_order(ctx: RankContext, calls: Calls) -> Calls:
    return tuple(_ordered(ctx.text, c) if c.tool == RANKING else c for c in calls)


def _ordered(text: str, call: PlannedCall) -> PlannedCall:
    """조건 없는 순위는 질문 전체, 조건 순위는 질문 속 조건 기준값 뒤 문장의 방향 어휘로 정한다(조건 쪽 어휘를 섞지 않게)."""
    if call.args.get("condition_metric"):
        tail = _after_threshold(text, call.args.get("threshold"))
        want = _direction(tail) if tail is not None else None
    else:
        want = None if _IN_CONDITION.search(text) else _direction(text)
    return _order(call, want) if want else call


def _direction(text: str) -> str | None:
    bottom, top = bool(_BOTTOM.search(text)), bool(_TOP.search(text))
    return None if bottom == top else "bottom" if bottom else "top"


def _after_threshold(text: str, threshold: object) -> str | None:
    """질문에 적힌 조건 기준값의 마지막 위치 뒤 문장. 기준값이 숫자가 아니거나 질문에 없으면 None."""
    if isinstance(threshold, bool) or not isinstance(threshold, int | float):
        return None
    shown = str(int(threshold)) if float(threshold).is_integer() else str(threshold)
    found = list(re.finditer(rf"(?<![\d.]){re.escape(shown)}(?:\.0+)?(?![\d.])", text))
    return text[found[-1].end() :] if found else None


def _order(call: PlannedCall, want: str) -> PlannedCall:
    if (call.args.get("order") or "top") == want:
        return call
    return _with(call, order=want) if want == "bottom" else _without(call, "order")


_PERIOD_EXTREMES = frozenset({"get_smp", "get_weather"})
_METRIC_TERMS = dict(_CONDITION_TERMS)  # SMP·기상 지표 이름 → 질문 속 표현
# 기간 값 자체를 묻는 어휘("SMP 평균과 …"): 기간 호출을 순위로 바꾸지 않는다
_PERIOD_VALUE = re.compile(r"(?<!주간)(?<!가중)평균|합계|합산|누적|총")  # SMP 종류 이름의 "평균"은 뺀다


def rank_extreme(ctx: RankContext, calls: Calls) -> Calls:
    linked = LINKED.search(ctx.text)
    if not linked or any(c.tool == RANKING for c in calls):
        return calls
    periods = [c for c in calls if c.tool in _PERIOD_EXTREMES]
    if len(periods) != 1:
        return calls
    source = periods[0]
    metric = "SMP" if source.tool == "get_smp" else source.args.get("metric")
    if source.tool == "get_smp" and source.args.get("kind", SMP_KIND) != SMP_KIND or not metric:
        return calls
    want = _extreme_direction(ctx.text[: linked.start()], metric)
    if want is None:
        return calls
    span = {k: source.args[k] for k in ("start_date", "end_date") if k in source.args}
    ranked = PlannedCall(
        RANKING, {"metric": metric, **span, "n": 1, **({"order": "bottom"} if want == "bottom" else {})}
    )
    return tuple(ranked if c is source else c for c in calls)


def _extreme_direction(before: str, metric: str) -> str | None:
    """ "그날" 앞에서 그 지표 바로 뒤 구간의 방향. 지표가 없거나, 구간에 다른 지표가 끼거나, 기간 값도 물으면 None."""
    term = _METRIC_TERMS.get(metric)
    found = term.search(before) if term else None
    if found is None or _PERIOD_VALUE.search(before):
        return None
    segment = before[found.end() :]
    if any(name != metric and pattern.search(segment) for name, pattern in _TARGET_TERMS):
        return None
    return _direction(segment)


def rank_both(ctx: RankContext, calls: Calls) -> Calls:
    sizes = {m.group(1): int(m.group(2)) for m in _RANK.finditer(ctx.text)}
    if set(sizes) != {"상위", "하위"}:
        return calls
    plain = [c for c in calls if c.tool == RANKING and not c.args.get("condition_metric")]
    added = []
    for call in plain:
        have = {(c.args.get("order") or "top") for c in plain if c.args.get("metric") == call.args.get("metric")}
        if len(have) == 1:
            other = "bottom" if have == {"top"} else "top"
            n = sizes["하위" if other == "bottom" else "상위"]
            flipped = _with(call, n=n, order="bottom") if other == "bottom" else _with(_without(call, "order"), n=n)
            if flipped not in added:
                added.append(flipped)
    return (*calls, *added)


def rank_scope(ctx: RankContext, calls: Calls) -> Calls:
    return tuple(
        _without(c, "facility_ids")
        if c.tool == RANKING and c.args.get("metric") in _PER_DAY and "facility_ids" in c.args
        else c
        for c in calls
    )
