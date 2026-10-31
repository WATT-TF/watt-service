"""합성 (질의 → 정답 도구 호출) 쌍 생성과 템플릿 단위 홀드아웃 분할.

분할 규칙(문장 단위 무작위 분할을 쓰지 않는다):
- 홀드아웃 묶음(도구 그룹, refuse는 사유별)마다 템플릿 일부(`holdout_template_ratio`, 그룹당 최소 1개, 템플릿이 하나뿐인 그룹은 제외)는 평가에만 쓴다.
- 설비마다 이름 별칭 일부(`holdout_alias_ratio`, 설비 ID는 항상 학습)는 평가에만 쓴다.
- 학습 전용 템플릿(`train_only`)은 홀드아웃 후보와 평가 샘플에서 빠진다(홀드아웃 기능 조합을 다른 문구로 학습에 채우는 용도).
- 별도 평가 전용 템플릿(`eval_only`)은 학습·기본 평가·홀드아웃 선택 어디에도 들어가지 않는다. 개수 표현 질의는 그룹 `count_expr`로
  묶어 학습 샘플의 `count_ratio`만큼만 뽑는다(`count_eval.py`가 평가 세트를 만든다).
- 학습 샘플은 학습 템플릿·학습 별칭만 쓴다. 평가 샘플은 홀드아웃 템플릿 또는 홀드아웃 별칭을 적어도 하나 쓴다.
- 같은 질의 문장은 학습·평가에 한 번만 나온다. 시드가 같으면 결과가 같다.
"""

from __future__ import annotations

import calendar
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from jsonschema import Draft202012Validator

from watt_data.query.common import ToolError
from watt_data.query.selection import expand_facilities

from .slots import SlotSampler
from .templates import TEMPLATES, Call, Template
from .templates.counted import COUNT_GROUP
from .templates.extras import EXTRA_GROUPS
from .vocab import Vocabulary

REFUSE_GROUP = "refuse"
PARTIAL_GROUP = "partial_overlap"  # 제공 기간과 일부만 겹치는 질의. 정답 형태가 판정 규칙 확정 전이라 기본으로 끈다
_MAX_TRIES_PER_SAMPLE = 50


@dataclass(frozen=True)
class GenerationConfig:
    seed: int = 20261028
    train_size: int = 4000
    eval_size: int = 800
    refuse_ratio: float = 0.2  # 정답이 refuse인 샘플 비율
    holdout_template_ratio: float = 0.2
    holdout_alias_ratio: float = 0.25
    include_partial_overlap: bool = False
    # 학습 샘플 중 개수 표현("N기") 질의 비율. 근거는 summary.json `count_expression`
    count_ratio: float = 0.08
    eval_count_size: int = 180  # 개수 표현 평가 세트(eval_count.jsonl) 건수. 0이면 만들지 않는다
    # replace: 개수 표현이 train_size 안에서 다른 샘플을 대체(e3). add: train_size는 개수 표현 없이 채우고 개수 표현을 더한다(e4)
    count_mode: str = "replace"
    keep_name_size: int = 0  # add 전용: 개수 표현 없는 본부·설치유형 질의(이름 유지) 추가 건수
    ghost_size: int = 0  # add 전용: 없는 설비 거부 추가 건수
    eval_seed: int = 0  # 0이면 seed. 평가 문장 추출만 바꾼다(홀드아웃 템플릿·별칭은 seed로 고정): 독립 평가셋용


@dataclass(frozen=True)
class HoldoutPlan:
    eval_templates: frozenset[str]
    train_aliases: Mapping[str, tuple[str, ...]]
    eval_aliases: Mapping[str, tuple[str, ...]]


@dataclass(frozen=True)
class Sample:
    question: str
    calls: tuple[Call, ...]
    template_id: str
    group: str
    split: str  # "train" | "eval"
    holdout: tuple[str, ...]  # 평가 샘플이 쓴 홀드아웃 요소: "template"·"alias"
    alternatives: tuple[tuple[Call, ...], ...] = ()  # 평가에서 함께 인정할 다른 계획(학습 목표는 calls)
    tags: tuple[str, ...] = ()  # 평가 결과를 나눠 볼 표지(개수 표현 평가 세트가 쓴다)


def _seeded(seed: int, purpose: str) -> random.Random:
    return random.Random(f"{seed}:{purpose}")


def _holdout_count(n: int, ratio: float) -> int:
    return 0 if n < 2 or ratio <= 0 else min(n - 1, max(1, round(n * ratio)))


def plan_holdout(vocab: Vocabulary, templates: Mapping[str, Template], config: GenerationConfig) -> HoldoutPlan:
    rng = _seeded(config.seed, "holdout")
    by_group: dict[str, list[str]] = {}
    for template_id in sorted(t for t in templates if not templates[t].train_only and not templates[t].eval_only):
        by_group.setdefault(templates[template_id].holdout_group, []).append(template_id)
    eval_templates: set[str] = set()
    for group in sorted(by_group):
        ids = by_group[group]
        eval_templates.update(rng.sample(ids, _holdout_count(len(ids), config.holdout_template_ratio)))
    train_aliases, eval_aliases = {}, {}
    for facility in vocab.facilities:
        facility_id, names = facility.aliases[0], list(facility.aliases[1:])
        held = rng.sample(names, _holdout_count(len(names), config.holdout_alias_ratio))
        train_aliases[facility_id] = (facility_id, *[n for n in names if n not in held])
        eval_aliases[facility_id] = tuple(n for n in names if n in held)
    return HoldoutPlan(frozenset(eval_templates), train_aliases, eval_aliases)


# ── 정답 정리·검증 ────────────────────────────────────────────────────
def _bounds(text: str, is_end: bool) -> date:
    """`YYYY-MM-DD`는 그날, `YYYY-MM`은 그달 1일(시작) 또는 말일(끝)."""
    if len(text) == 10:
        return date.fromisoformat(text)
    year, month = map(int, text.split("-"))
    return date(year, month, calendar.monthrange(year, month)[1] if is_end else 1)


class CallChecker:
    """선언 순서로 인자 정렬, JSON Schema 검증, 설비 이름 펼침, 조회 도구 기간이 제공 범위 안인지 확인.

    JSON Schema는 `facility_ids`를 문자열 배열로만 정의한다(값 목록 없음). 값은 도구 실행 때 data의
    `expand_facilities`가 펼치므로(설비ID·설비명·사업명·발전본부·설치유형 허용) 생성 단계에서도 같은 함수로 검사한다.
    """

    def __init__(self, vocab: Vocabulary) -> None:
        self._vocab = vocab
        self._master = vocab.facility_infos()
        self._validators = {name: Draft202012Validator(vocab.tool(name)["parameters"]) for name in vocab.tool_names()}

    def canonical(self, call: Call, *, allow_partial: bool = False) -> Call:
        """allow_partial: 기간이 제공 범위와 일부만 겹쳐야 한다(부분 겹침 템플릿용)."""
        order = list(self._vocab.tool(call.name)["parameters"]["properties"])
        unknown = set(call.arguments) - set(order)
        if unknown:
            raise ValueError(f"{call.name}: 선언에 없는 인자 {sorted(unknown)}")
        arguments = {key: call.arguments[key] for key in order if key in call.arguments}
        errors = sorted(e.message for e in self._validators[call.name].iter_errors(arguments))
        if errors:
            raise ValueError(f"{call.name}: {errors}")
        if "facility_ids" in arguments:
            selection = expand_facilities(arguments["facility_ids"], self._master)
            if isinstance(selection, ToolError):
                raise ValueError(f"{call.name}: {selection.message}")
        if call.name != REFUSE_GROUP and "start_date" in arguments:
            lo, hi = self._vocab.supported
            first, last = _bounds(arguments["start_date"], False), _bounds(arguments["end_date"], True)
            inside = lo <= first <= last <= hi
            straddles = first <= last and first <= hi and last >= lo and not inside
            if not (straddles if allow_partial else inside):
                raise ValueError(f"{call.name}: 기간 {first}~{last}가 제공 범위({lo}~{hi})와 맞지 않음")
        return Call(call.name, arguments)


# ── 생성 ──────────────────────────────────────────────────────────────
Reject = Callable[[str], bool]


@dataclass(frozen=True)
class Generated:
    train: list[Sample]
    eval: list[Sample]
    plan: HoldoutPlan
    rejected_public: int  # 공개 질문과 너무 비슷해 버린 후보 수


class _Retry(Exception):
    """같은 호출이 두 번 나온 경우처럼 버리고 다시 뽑을 샘플."""


Plans = tuple[tuple[Call, ...], ...]


def _fill(
    template: Template, sampler: SlotSampler, checker: CallChecker
) -> tuple[str, tuple[Call, ...], list[tuple[str, str]], Plans]:
    sampler.used_aliases.clear()
    question, calls, *rest = template.fill(sampler)
    allow_partial = template.group == PARTIAL_GROUP
    canonical = tuple(checker.canonical(c, allow_partial=allow_partial) for c in calls)
    if len(set(map(repr, canonical))) != len(canonical):
        raise _Retry
    alternatives = tuple(
        tuple(checker.canonical(c, allow_partial=allow_partial) for c in plan) for plan in (rest[0] if rest else ())
    )
    return question, canonical, list(sampler.used_aliases), alternatives


Accept = Callable[[Template, str, tuple[Call, ...], list[tuple[str, str]], Plans], Sample | None]


def _draw(
    size: int,
    rng: random.Random,
    sampler: SlotSampler,
    pool: Sequence[Template],
    refuse_ratio: float,
    checker: CallChecker,
    accept: Accept,
    extra: Sequence[Template] = (),
    extra_ratio: float = 0.0,
) -> list[Sample]:
    """그룹(refuse 여부 → 조회 그룹 균등)을 먼저 정하고, 그 그룹 안에서 받아들여질 때까지 다시 뽑는다.

    extra: 그룹 균등 뽑기와 따로 `extra_ratio` 확률로 뽑는 템플릿(없으면 난수를 쓰지 않아 기존 결과가 그대로다).
    """
    by_group: dict[str, list[Template]] = {}
    for item in sorted(pool, key=lambda t: t.template_id):
        by_group.setdefault(item.group, []).append(item)
    query_groups = sorted(g for g in by_group if g != REFUSE_GROUP)
    samples: list[Sample] = []
    for _ in range(size * _MAX_TRIES_PER_SAMPLE):
        if len(samples) >= size:
            break
        if extra and rng.random() < extra_ratio:
            candidates = list(extra)
        else:
            use_refuse = REFUSE_GROUP in by_group and (not query_groups or rng.random() < refuse_ratio)
            candidates = by_group[REFUSE_GROUP if use_refuse else rng.choice(query_groups)]
        for _try in range(_MAX_TRIES_PER_SAMPLE):
            template = rng.choice(candidates)
            try:
                sample = accept(template, *_fill(template, sampler, checker))
            except _Retry:
                continue
            if sample is not None:
                samples.append(sample)
                break
    return samples


def generate(
    vocab: Vocabulary,
    config: GenerationConfig,
    templates: Mapping[str, Template] = TEMPLATES,
    reject: Reject | None = None,
) -> Generated:
    """reject: 받아들이면 안 되는 문장 판정(공개 질문 오염 제거). 버린 수는 `rejected_public`."""
    if not config.include_partial_overlap:
        templates = {tid: t for tid, t in templates.items() if t.group != PARTIAL_GROUP}
    plan = plan_holdout(vocab, templates, config)
    checker = CallChecker(vocab)
    seen: set[str] = set()
    rejected = 0
    held_aliases = {(fid, alias) for fid, names in plan.eval_aliases.items() for alias in names}

    def fresh(question: str) -> bool:
        nonlocal rejected
        if question in seen:
            return False
        if reject is not None and reject(question):
            rejected += 1
            return False
        seen.add(question)
        return True

    def accept_train(template, question, calls, _used, alternatives) -> Sample | None:
        if not fresh(question):
            return None
        return Sample(question, calls, template.template_id, template.group, "train", (), alternatives)

    def accept_eval(template, question, calls, used, alternatives) -> Sample | None:
        hits = (
            ("template", template.template_id in plan.eval_templates),
            ("alias", any(pair in held_aliases for pair in used)),
        )
        reasons = tuple(reason for reason, hit in hits if hit)
        if not reasons or not fresh(question):
            return None
        return Sample(question, calls, template.template_id, template.group, "eval", reasons, alternatives)

    counted = sorted(
        (t for t in templates.values() if t.group == COUNT_GROUP and t.train_only), key=lambda t: t.template_id
    )
    train_pool = [
        t
        for t in templates.values()
        if t.template_id not in plan.eval_templates
        and not t.eval_only
        and t.group != COUNT_GROUP
        and t.group not in EXTRA_GROUPS
    ]
    rng = _seeded(config.seed, "train")
    train = _draw(
        config.train_size,
        rng,
        SlotSampler(vocab, rng, plan.train_aliases),
        train_pool,
        config.refuse_ratio,
        checker,
        accept_train,
        counted,
        config.count_ratio,
    )
    rng = _seeded(config.eval_seed or config.seed, "eval")
    all_aliases = {f.facility_id: f.aliases for f in vocab.facilities}
    eval_samples = _draw(
        config.eval_size,
        rng,
        SlotSampler(vocab, rng, all_aliases, prefer=plan.eval_aliases),
        [t for t in templates.values() if not t.train_only and not t.eval_only],
        config.refuse_ratio,
        checker,
        accept_eval,
    )
    if len(train) < config.train_size or len(eval_samples) < config.eval_size:
        raise RuntimeError(f"요청 건수를 채우지 못함: train {len(train)}, eval {len(eval_samples)}")
    return Generated(train, eval_samples, plan, rejected)
