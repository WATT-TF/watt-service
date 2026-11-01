"""개수 표현("N기") 질의의 정답 설비 집합. 순수 함수: 설비 마스터 → 집합 목록.

라벨 규칙(DEC-20261028-04 2절):
- 개수 표현이 있으면 그 개수의 설비 ID를 나열하고, 없으면 본부 이름을 쓴다.
- 등재 여부는 마스터 사업현황_사업명이 미등재인지로 판단한다(`Facility.project_name`이 빈 문자열). 설비 ID는 코드에 두지 않는다.
- 집합: 본부 N=등재수 → 그 본부의 등재 설비 / 본부 N=전체수 → 그 본부 전체 / "보령·신보령 6기"처럼 본부를 모두 나열한 N=등재 합계 →
  등재 설비 전부 / 본부 없는 N=등재 합계 → 등재 설비 전부 / 본부 없는 N=전체 설비 수 → 전체 설비.
- N이 어느 집합과도 맞지 않는 경우와 설치유형 N기는 만들지 않는다. "N기 중"·"N기 전체"는 같은 집합이다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .vocab import Vocabulary, headquarters_short

# "N기" 뒤에 붙는 말. 같은 집합을 가리킨다("N기 중"·"N기 전체"는 구별하지 않는다)
_FORMS = ("{n}기", "{n}기 중", "{n}기 전체", "{n}기 설비", "{n}기 설비 전체", "{n}기 태양광")
_BARE_SCOPES = ("", "전체", "전 설비")  # 본부를 말하지 않는 표현


@dataclass(frozen=True)
class CountSet:
    kind: str  # hq_registered | hq_all | total_registered | total_all
    ids: tuple[str, ...]  # 마스터 순서
    scopes: tuple[str, ...]  # 개수 앞에 오는 표현. 빈 문자열 = 본부를 말하지 않음
    headquarters: str | None  # 본부 집합이면 정식 본부명

    @property
    def n(self) -> int:
        return len(self.ids)

    def phrases(self) -> tuple[str, ...]:
        """질의에 쓸 개수 표현("보령 4기 중" 등). 같은 말이 겹치면 한 번만."""
        found: dict[str, None] = {}
        for scope in self.scopes:
            for form in _FORMS:
                if scope == "전체" and "전체" in form:
                    continue
                found[" ".join(f"{scope} {form.format(n=self.n)}".split())] = None
        return tuple(found)


def count_sets(vocab: Vocabulary) -> tuple[CountSet, ...]:
    """본부별 (등재, 전체)와 전체 합계 (등재, 전체). 등재 = 전체이면 하나만 둔다."""
    sets: list[CountSet] = []
    for hq in vocab.headquarters:
        members = [f for f in vocab.facilities if f.headquarters == hq]
        scopes = (headquarters_short(hq), f"{headquarters_short(hq)}본부", hq)
        registered = tuple(f.facility_id for f in members if f.project_name)
        everyone = tuple(f.facility_id for f in members)
        if registered and registered != everyone:
            sets.append(CountSet("hq_registered", registered, scopes, hq))
        if everyone:
            sets.append(CountSet("hq_all", everyone, scopes, hq))
    registered = tuple(f.facility_id for f in vocab.facilities if f.project_name)
    everyone = tuple(f.facility_id for f in vocab.facilities)
    all_hq_scope = "·".join(headquarters_short(hq) for hq in vocab.headquarters)
    if registered and registered != everyone:
        # 본부를 모두 나열한 표현은 등재 합계에만 쓴다(규칙에 적힌 형태)
        sets.append(CountSet("total_registered", registered, (*_BARE_SCOPES, all_hq_scope), None))
    if everyone:
        sets.append(CountSet("total_all", everyone, _BARE_SCOPES, None))
    return _drop_ambiguous(sets)


def _drop_ambiguous(sets: Sequence[CountSet]) -> tuple[CountSet, ...]:
    """같은 표현이 서로 다른 집합을 가리키면 둘 다 뺀다(라벨이 정해지지 않는 질의는 만들지 않는다)."""
    owners: dict[str, set[tuple[str, ...]]] = {}
    for item in sets:
        for phrase in item.phrases():
            owners.setdefault(phrase, set()).add(item.ids)
    clash = {phrase for phrase, ids in owners.items() if len(ids) > 1}
    kept = []
    for item in sets:
        scopes = tuple(
            scope
            for scope in item.scopes
            if not clash.intersection(CountSet(item.kind, item.ids, (scope,), item.headquarters).phrases())
        )
        if scopes:
            kept.append(CountSet(item.kind, item.ids, scopes, item.headquarters))
    return tuple(kept)


def kind_of(sets: Sequence[CountSet], ids: Sequence[str]) -> str | None:
    """정답 설비 ID 목록이 어느 집합인지(없으면 None)."""
    return next((s.kind for s in sets if s.ids == tuple(ids)), None)


def baseline_ids(vocab: Vocabulary, item: CountSet) -> frozenset[str]:
    """개수 표현을 무시하고 본부 이름(본부 없으면 `facility_ids` 생략)으로 답했을 때 펼쳐지는 설비 집합."""
    if item.headquarters is None:
        return frozenset(f.facility_id for f in vocab.facilities)
    return frozenset(f.facility_id for f in vocab.facilities if f.headquarters == item.headquarters)
