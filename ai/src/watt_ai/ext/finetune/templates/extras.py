"""추가 학습 전용 템플릿(e4). 기본 학습 분포·홀드아웃·평가에 섞이지 않고, `compose.py`가 건수를 정해 따로 뽑는다.

- `kn_<도구>`  개수 표현 없는 본부·설치유형 질의 → 정식 이름을 그대로 넘긴다(개수 표현 학습이 이름 유지를 해치지 않게 하는 대조).
- `gh_<도구>`  마스터에 없는 설비 → 설비 ID를 만들지 않고 `refuse(item_not_in_data)`.

도구별 기간·질의 끝말은 개수 표현 템플릿의 빌더(`counted._BUILDERS`)를 그대로 쓴다. 새 도구 = 그 빌더 한 줄.
"""

from __future__ import annotations

from collections.abc import Callable

from ..slots import SlotSampler
from .base import Filled, call, template, tidy
from .counted import _BUILDERS, _FRAMES, ROLE_SEEN, Built
from .refusal import ITEM

KEEP_NAME_GROUP, GHOST_GROUP = "keep_name", "ghost_refuse"
EXTRA_GROUPS = frozenset({KEEP_NAME_GROUP, GHOST_GROUP})


def _register(abbr: str, build: Callable[[SlotSampler, bool], Built]) -> None:
    @template(f"kn_{abbr}", KEEP_NAME_GROUP, train_only=True)
    def keep_name(s: SlotSampler) -> Filled:
        target = s.group()
        p_text, ask, make = build(s, True)
        frame = s.choice(_FRAMES[ROLE_SEEN])
        return tidy(frame.format(p=p_text, t=target.text, ask=ask)), [make(target.ids)]

    @template(f"gh_{abbr}", GHOST_GROUP, train_only=True)
    def ghost(s: SlotSampler) -> Filled:
        name = s.ghost_facility()
        p_text, ask, _ = build(s, True)
        frame = s.choice(_FRAMES[ROLE_SEEN])
        return tidy(frame.format(p=p_text, t=name, ask=ask)), [call("refuse", reason=ITEM, requested=f"{name} {ask}")]


for _abbr, _build in _BUILDERS.values():
    _register(_abbr, _build)
