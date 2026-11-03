"""결정론적 헬퍼: 설비 별칭 → 설비 ID, 질문 속 기간 표현 → 시작·끝 날짜.

규칙 해석기(예비 경로)와 LLM 계획(주 경로)의 힌트·인자 검증이 같이 쓴다(DEC-20261027-03).
모두 순수 함수다. 설비마스터(00) 행은 호출하는 쪽이 읽어 넘긴다. 공개 질문 문구에 맞춘 예외는 두지 않는다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from .hints_period import PeriodHint, clamp, month_numbers, outside, parse_period

__all__ = [
    "FacilityAliases",
    "FacilityScope",
    "GROUP_SUFFIX",
    "PeriodHint",
    "build_aliases",
    "clamp",
    "compact",
    "month_numbers",
    "outside",
    "parse_period",
    "resolve_facilities",
    "resolve_scope",
]

_SEPARATORS = re.compile(r"[\s\-_#·ㆍ,./()\[\]{}]+")
_UNIT_NUMBER = re.compile(r"#?\s*(\d+)")
GROUP_SUFFIX = "발전본부"  # 00 마스터 `발전본부` 값의 끝말. 떼면 줄임 이름(본부 나열 표현 인식용)
_UNREGISTERED = "미등재"  # 00 마스터 `사업현황_사업명`에서 사업현황에 없는 설비 표시
# 뒤는 어절 끝이나 조사만 받는다("6기가와트시"·"3기간"은 설비 수가 아니다)
_COUNT = r"(\d+)\s*기(?:의|는|은|이|을|를|와|과|도|로|만|에|중|에서|에는|에도|로는|까지|부터)?(?![가-힣])"
# 묶음 안의 일부를 물을 수 있는 말. 있으면 일부 설비만 계산해도 맞는 답일 수 있어 차단하지 않는다
_MAY_NARROW = re.compile(r"\d+\s*기\S*\s*(?:중|가운데|외)|\d+\s*기(?:중|외)|제외|빼고|뺀|말고|이외|나머지")
_UNIT_MENTION = re.compile(r"#\s*(\d+)")
_EXCLUDED = re.compile(r"\d+\s*기\S*\s*(?:제외|빼고|말고|이외|외에)")
_ANY_COUNT = re.compile(rf"(?<![\d가-힣#]){_COUNT}")
_AFTER_GROUP = rf"\s*(?:화력)?\s*(?:태양광)?\s*{_COUNT}"


def compact(value: str) -> str:
    """비교용 정규화: NFKC·대소문자 무시·공백과 구분 기호 제거."""
    return _SEPARATORS.sub("", unicodedata.normalize("NFKC", value).casefold())


@dataclass(frozen=True)
class FacilityAliases:
    """정규화한 별칭 → 설비 ID, 설비 ID → 표시 이름."""

    aliases: Mapping[str, str]
    names: Mapping[str, str]
    groups: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # 발전본부 이름 → 소속 설비 ID(마스터 순서)
    registered: frozenset[str] = frozenset()  # 사업현황에 등재된 설비 ID("N기" 해석용)

    def __post_init__(self) -> None:
        object.__setattr__(self, "aliases", MappingProxyType(dict(self.aliases)))
        object.__setattr__(self, "names", MappingProxyType(dict(self.names)))
        object.__setattr__(self, "groups", MappingProxyType({k: tuple(v) for k, v in self.groups.items()}))


@dataclass(frozen=True)
class FacilityScope:
    """질문이 가리키는 설비 범위. `groups`는 본부 이름 그대로(설비 펼침은 registry가 한다), `named`는 직접 지명한 설비 ID.

    `everything`: 모든 본부를 나란히 적었다(전체 설비 = 설비 인자 생략). 이때 다른 범위는 비운다.
    `counted`: `named`가 "N기" 표현을 펼친 설비 ID다(설비끼리 비교하라는 뜻이 아니다).
    "N기 중 #3"처럼 개별 설비도 지명했거나 "N기를 제외한"이면 범위를 좁힌 말이라 개수로 펼치지 않는다.
    """

    named: tuple[str, ...] = ()
    groups: tuple[str, ...] = ()
    everything: bool = False
    counted: bool = False
    whole: bool = False  # `counted`이고 좁히는 말이 없다: 그 설비 전부를 물었다("N기" 차단 대상)


def build_aliases(rows: Iterable[Mapping[str, str | None]]) -> FacilityAliases:
    """설비마스터 행(`설비ID`·`사업현황_사업명`·`발전설비명_원본`)에서 별칭표를 만든다."""
    aliases: dict[str, str] = {}
    names: dict[str, str] = {}
    groups: dict[str, list[str]] = {}
    registered: set[str] = set()
    for row in rows:
        facility_id = (row.get("설비ID") or "").strip()
        if not facility_id:
            continue
        headquarters = (row.get("발전본부") or "").strip()
        if headquarters:
            groups.setdefault(headquarters, []).append(facility_id)
        project = (row.get("사업현황_사업명") or "").strip()
        if project and _UNREGISTERED not in project:
            registered.add(facility_id)
        display = (row.get("사업현황_사업명") or row.get("발전설비명_원본") or facility_id).strip()
        names[facility_id] = display
        candidates = {
            facility_id,
            row.get("발전설비명_원본") or "",
            row.get("사업현황_사업명") or "",
            display.replace("태양광", ""),
        }
        for candidate in candidates:
            key = compact(candidate)
            if key:
                aliases[key] = facility_id
        # "보령 #3"·"3호기"처럼 사람이 쓰는 형태
        match = _UNIT_NUMBER.search(display)
        if match:
            number = match.group(1)
            for candidate in (f"보령{number}", f"보령{number}호기", f"보령#{number}"):
                aliases[compact(candidate)] = facility_id
    return FacilityAliases(aliases, names, {k: tuple(v) for k, v in groups.items()}, frozenset(registered))


def resolve_scope(question: str, table: FacilityAliases) -> FacilityScope:
    """질문의 설비 범위. 본부 이름은 본부로, 모든 본부의 줄임 이름(본부 이름에서 `GROUP_SUFFIX`를 뺀 것)을
    나란히 적은 표현(예: 두 본부를 `·`·`,`·`와`로 이은 것)은 전체 설비로 읽는다. 남은 부분에서 설비 별칭을 찾는다.

    본부·전체 표현을 먼저 지워야 줄임 이름과 같은 설비 별칭(본부 이름과 같은 사업명)이 한 설비로 잡히지 않는다.
    """
    counted, rest = _counted(unicodedata.normalize("NFKC", question), table)
    everything = _all_groups(rest, table)
    if everything is not None:
        whole = bool(counted) and not _MAY_NARROW.search(unicodedata.normalize("NFKC", question))
        return FacilityScope(counted, everything=not counted, counted=bool(counted), whole=whole)
    text = compact(rest)
    groups, text = _groups_in(text, table)
    units = {int(n) for n in _UNIT_MENTION.findall(rest)}
    picked = tuple(f for f in counted if _unit_of(f, table) in units)
    if picked:  # "N기 중 #3": 묶음 안의 특정 설비를 물었다
        return FacilityScope(picked)
    aliases = _aliases_in(text, table)
    if counted and not aliases and not groups:
        whole = not _MAY_NARROW.search(unicodedata.normalize("NFKC", question))
        return FacilityScope(counted, counted=True, whole=whole)
    if counted:  # 개별 설비·본부를 함께 말했다: 개수 표현은 범위를 정하지 않는다
        return _scope_without_count(question, table)
    return FacilityScope(aliases, groups)


def _groups_in(text: str, table: FacilityAliases) -> tuple[tuple[str, ...], str]:
    """본문에 나온 본부와 그 이름을 지운 본문. 긴 이름부터 지워, 다른 본부 이름 안에 든 짧은 이름이 잡히지 않게 한다."""
    found: set[str] = set()
    for group in sorted(table.groups, key=lambda g: len(compact(g)), reverse=True):
        if compact(group) and compact(group) in text:
            found.add(group)
            text = text.replace(compact(group), " ")
    return tuple(g for g in table.groups if g in found), text


def _unit_of(facility_id: str, table: FacilityAliases) -> int | None:
    match = _UNIT_MENTION.search(table.names.get(facility_id, ""))
    return int(match.group(1)) if match else None


def _scope_without_count(question: str, table: FacilityAliases) -> FacilityScope:
    """개수 표현을 지운 문장의 범위. 지운 자리에 본부 줄임 이름이 남지 않게 표현 전체를 뺀다."""
    _, rest = _counted(unicodedata.normalize("NFKC", question), table)
    text = compact(rest)
    groups, text = _groups_in(text, table)
    return FacilityScope(_aliases_in(text, table), groups)


def _counted(text: str, table: FacilityAliases) -> tuple[tuple[str, ...], str]:
    """ "N기" 표현 → 설비 ID와 그 표현을 지운 문장(DEC-20261028-04 "N기" 해석). 개수가 맞지 않으면 해석하지 않는다."""
    if _EXCLUDED.search(text):
        return (), text
    everyone = tuple(f for ids in table.groups.values() for f in ids)
    listed = _all_groups(text, table)
    if listed is not None:
        at = text.index(listed)
        match = re.compile(_AFTER_GROUP).match(text, at + len(listed))
        ids = _by_count(int(match.group(1)), everyone, table) if match else ()
        if match and ids:
            return ids, f"{text[:at]} {text[match.end() :]}"
    found: list[str] = []
    rest = text
    for pattern, members in _group_counts(table):
        for match in reversed(list(pattern.finditer(rest))):
            ids = _by_count(int(match.group(1)), members, table)
            if ids:
                found = [*ids, *found]
                rest = f"{rest[: match.start()]} {rest[match.end() :]}"
    bare = [(m, ids) for m in _ANY_COUNT.finditer(rest) if (ids := _by_count(int(m.group(1)), everyone, table))]
    if bare and (found or len(bare) > 1):  # "8기 중 6기"처럼 개수가 둘이면 어느 쪽인지 알 수 없다
        return (), text
    if bare:
        match, ids = bare[0]
        return ids, f"{rest[: match.start()]} {rest[match.end() :]}"
    return tuple(dict.fromkeys(found)), rest


def _group_counts(table: FacilityAliases) -> list[tuple[re.Pattern[str], tuple[str, ...]]]:
    """본부 이름·줄임 이름 + "N기" 패턴과 소속 설비. 다른 이름의 일부(줄임 이름이 긴 이름의 끝)는 잡지 않는다."""
    result = []
    for group, members in table.groups.items():
        short = group.removesuffix(GROUP_SUFFIX)
        names = "|".join(re.escape(x) for x in dict.fromkeys((group, short)) if x)
        result.append((re.compile(rf"(?<![가-힣])(?:{names}){_AFTER_GROUP}"), members))
    return result


def _by_count(count: int, members: tuple[str, ...], table: FacilityAliases) -> tuple[str, ...]:
    """등재 설비 수와 같으면 등재 ID, 전체 수와 같으면 전체 ID, 둘 다 아니면 빈 값(마스터 순서)."""
    registered = tuple(f for f in members if f in table.registered)
    if count == len(registered):
        return registered
    return members if count == len(members) else ()


def resolve_facilities(question: str, table: FacilityAliases) -> tuple[str, ...]:
    """질문에 나온 설비 ID 후보(본부는 소속 설비로 펼친다, 전체 설비 표현이면 빈 값). 인자 검증 힌트용."""
    scope = resolve_scope(question, table)
    found = [f for group in scope.groups for f in table.groups[group]] + list(scope.named)
    return tuple(dict.fromkeys(found))


def _all_groups(question: str, table: FacilityAliases) -> str | None:
    shorts = [g[: -len(GROUP_SUFFIX)] for g in table.groups if g.endswith(GROUP_SUFFIX) and len(g) > len(GROUP_SUFFIX)]
    if len(shorts) < 2 or len(shorts) != len(table.groups):
        return None
    name = "|".join(re.escape(x) for x in sorted(shorts, key=len, reverse=True))
    pattern = re.compile(rf"(?:{name})(?:\s*(?:[·ㆍ,/]|와|과|및)\s*(?:{name}))+")
    text = unicodedata.normalize("NFKC", question)
    for match in pattern.finditer(text):
        if set(re.findall(name, match.group(0))) == set(shorts):
            return match.group(0)
    return None


def _aliases_in(normalized: str, table: FacilityAliases) -> tuple[str, ...]:
    """정규화한 문장에 나온 설비 ID를 처음 나온 순서로 낸다. 같은 위치면 긴 별칭이 먼저다."""

    def order(alias: str) -> tuple[int, int]:
        position = normalized.find(alias)
        return (position if position >= 0 else len(normalized), -len(alias))

    found: list[str] = []
    for alias in sorted(table.aliases, key=order):
        if alias and alias in normalized:
            facility_id = table.aliases[alias]
            if facility_id not in found:
                found.append(facility_id)
    return tuple(found)
