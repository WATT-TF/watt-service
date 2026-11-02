"""실행 후 판정: 최종 계획이 질문의 "N기" 설비를 다 계산했는지(DEC-20261028-04). 빠지면 흐름이 답을 내지 않는다.

인자 검증(`planning.arg_check`)은 재계획을 돕는 지적이고 차단하지 않는다. 이 모듈은 마지막 계획까지 보고 차단 근거를 낸다.
개수보다 많은 설비를 계산한 경우(본부 이름으로 부른 호출 등)와 "N기 중"·"제외"처럼 일부를 물을 수 있는 질문은 보지 않는다.
맞는 답을 막지 않는 쪽을 택했으므로 틀린 값을 모두 잡지는 못한다.
"""

from __future__ import annotations

from collections.abc import Sequence

from watt_data.query.frames import Frames

from .hints import FacilityAliases, build_aliases, resolve_scope


class CountCheck:
    """별칭표는 처음 부를 때 그 `Frames`의 00 마스터로 만든다."""

    def __init__(self) -> None:
        self._aliases: FacilityAliases | None = None

    def __call__(self, question: str, used: Sequence[Sequence[str]], frames: Frames) -> tuple[str, ...]:
        """ "N기"로 물은 설비 중 어떤 호출도 계산하지 않은 설비. 설비 값을 계산한 호출이 없으면 빈 값이다."""
        if self._aliases is None:
            self._aliases = build_aliases(frames.master)
        scope = resolve_scope(question, self._aliases)
        calls = [ids for ids in used if ids]
        if not scope.whole or not calls:
            return ()
        covered = {facility for ids in calls for facility in ids}
        return tuple(f for f in scope.named if f not in covered)
