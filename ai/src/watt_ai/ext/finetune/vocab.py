"""생성 재료: 설비(ID·이름 변형·본부·설치유형·데이터 기간), 제공 기간, 도구 선언.

이름 변형은 마스터 이름에 일반 규칙(공백 제거, `#N` ↔ `N호`)만 적용해 만든다. 특정 설비를 위한 예외는 두지 않는다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from watt_data.query import registry
from watt_data.query.frames import Frames, load_frames
from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START, FacilityInfo

_HASH_NUMBER = re.compile(r"\s*#\s*(\d+)\s*")
_HQ_SUFFIX = "발전본부"


@dataclass(frozen=True)
class Facility:
    facility_id: str
    name: str
    project_name: str
    headquarters: str
    install_type: str
    aliases: tuple[str, ...]  # 질의에 쓸 이름(설비 ID 포함, 첫 번째가 ID)
    first_day: date
    last_day: date


@dataclass(frozen=True)
class Vocabulary:
    facilities: tuple[Facility, ...]
    headquarters: tuple[str, ...]
    install_types: tuple[str, ...]
    supported: tuple[date, date]
    tools: tuple[dict[str, Any], ...]  # registry 선언 JSON 그대로(학습·서빙 공용)

    def tool(self, name: str) -> dict[str, Any]:
        for declaration in self.tools:
            if declaration["function"]["name"] == name:
                return declaration["function"]
        raise KeyError(name)

    def tool_names(self) -> tuple[str, ...]:
        return tuple(declaration["function"]["name"] for declaration in self.tools)

    def enum(self, tool: str, prop: str) -> tuple[str, ...]:
        return tuple(self.tool(tool)["parameters"]["properties"][prop]["enum"])

    def facility_infos(self) -> tuple[FacilityInfo, ...]:
        """data `expand_facilities`에 넘길 마스터 행(설비ID·원본명·사업명·본부·설치유형)."""
        return tuple(
            FacilityInfo(f.facility_id, f.name, f.project_name, f.headquarters, f.install_type) for f in self.facilities
        )


def _spaced(text: str) -> str:
    return " ".join(text.split())


def name_variants(name: str) -> list[str]:
    """마스터 이름 하나의 표기 변형. 원문이 먼저, 중복 없음."""
    if not name:
        return []
    base = _spaced(name)
    hash_spaced = _spaced(_HASH_NUMBER.sub(lambda m: f" #{m.group(1)} ", base))
    ho = _spaced(_HASH_NUMBER.sub(lambda m: f" {m.group(1)}호 ", base))
    candidates = [base, hash_spaced, base.replace(" ", ""), ho, ho.replace(" ", "")]
    result: list[str] = []
    for candidate in candidates:
        if candidate and candidate not in result:
            result.append(candidate)
    return result


def headquarters_short(headquarters: str) -> str:
    """`보령발전본부` → `보령`. 접미어가 없으면 그대로."""
    return headquarters[: -len(_HQ_SUFFIX)] if headquarters.endswith(_HQ_SUFFIX) else headquarters


def build_vocabulary(
    infos: Sequence[FacilityInfo],
    periods: Mapping[str, tuple[date, date]],
    tools: Sequence[dict[str, Any]],
    supported: tuple[date, date] = (SUPPORTED_START, SUPPORTED_END),
) -> Vocabulary:
    """순수 함수: 마스터 행·데이터 기간·선언 → 생성 재료. 데이터 기간이 없는 설비는 뺀다."""
    facilities = []
    for info in infos:
        if info.facility_id not in periods:
            continue
        aliases = [info.facility_id]
        for name in (info.name, info.project_name):
            aliases.extend(v for v in name_variants(name) if v not in aliases)
        first, last = periods[info.facility_id]
        facilities.append(
            Facility(
                facility_id=info.facility_id,
                name=info.name,
                project_name=info.project_name,
                headquarters=info.headquarters,
                install_type=info.install_type,
                aliases=tuple(aliases),
                first_day=first,
                last_day=last,
            )
        )
    return Vocabulary(
        facilities=tuple(facilities),
        headquarters=tuple(dict.fromkeys(f.headquarters for f in facilities if f.headquarters)),
        install_types=tuple(dict.fromkeys(f.install_type for f in facilities if f.install_type)),
        supported=supported,
        tools=tuple(tools),
    )


def load_vocabulary(frames: Frames | None = None) -> Vocabulary:
    """제공 데이터(`WATT_DATA_DIR`)와 registry 선언으로 생성 재료를 만든다."""
    frames = frames or load_frames()
    return build_vocabulary(frames.facilities, frames.facility_periods, registry.declarations())
