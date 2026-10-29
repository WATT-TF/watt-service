"""누출 검사 허용 어휘 중 "데이터 사전 어휘"(DEC-20261028-05): 공개 질문과 무관하게 제공 데이터와
확정 도구 선언에 이미 있는 말. 손으로 고른 단어 목록이 아니라 데이터·선언에서 뽑는다(기간 단위만 고정 목록).

- 00 설비마스터 전체(설비명·본부·설치유형·비고, 기존 허용 범위)
- 01~04 CSV의 첫 줄(열 이름)만. 값이 들어 있는 행은 넣지 않는다
- 도구 선언의 enum 값(지표명·집계·SMP 종류·사유 코드)
- 기간 단위 낱말(`PERIOD_UNITS`)

질문 원문·질문 ID 검사와 생성 문장 검사(`leakage_synthetic`)는 이 목록과 관계없이 항상 수행한다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

PERIOD_UNITS = ("상반기", "하반기", "분기별", "연도별", "월별", "일별", "연간", "월간")
_HEADER_FILES = ("01", "02", "03", "04")


def _read(path: Path, *, first_line: bool) -> str:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return ""
    return text.split("\n", 1)[0] if first_line else text


def _enum_values(node: Any) -> Iterable[str]:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "enum" and isinstance(value, list):
                yield from (str(v) for v in value)
            else:
                yield from _enum_values(value)
    elif isinstance(node, list):
        for item in node:
            yield from _enum_values(item)


def data_dictionary_sources(files: Mapping[str, Path], declarations: Sequence[dict[str, Any]]) -> dict[str, str]:
    """출처 → 그 출처의 원문(토큰화는 호출 쪽). 파일이 없으면 그 출처는 빈 문자열."""
    sources = {"00_master": _read(files["00"], first_line=False) if "00" in files else ""}
    for prefix in _HEADER_FILES:
        sources[f"{prefix}_columns"] = _read(files[prefix], first_line=True) if prefix in files else ""
    sources["tool_enums"] = " ".join(_enum_values(list(declarations)))
    sources["period_units"] = " ".join(PERIOD_UNITS)
    return sources
