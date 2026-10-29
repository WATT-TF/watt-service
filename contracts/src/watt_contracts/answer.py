"""06 답변 스키마 계약.

스키마 원본은 에임위드 배포본을 그대로 둔다. 바꾸지 않는다. 지금 파일은 v1.0 동결본(2026-10-29 배포, 파일명은
`06_answer_schema_v0.1.json` 그대로)이다.
코드표(status·caveat·근거 파일명)는 스키마에서 읽어 한 곳에서만 정의되게 한다.
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

SCHEMA_VERSION = "v1.0"  # 파일명은 배포본과 같은 v0.1 그대로(07 과제명세서: 동결본은 같은 파일명으로 교체)
_SCHEMA_RESOURCE = files("watt_contracts") / "schemas" / "06_answer_schema_v0.1.json"


def schema_path() -> Path:
    """스키마 파일 경로(편집 가능 설치 기준)."""
    return Path(str(_SCHEMA_RESOURCE))


@lru_cache(maxsize=1)
def load_schema() -> dict[str, Any]:
    return json.loads(_SCHEMA_RESOURCE.read_text(encoding="utf-8"))


def validator() -> Draft202012Validator:
    return Draft202012Validator(load_schema(), format_checker=FormatChecker())


def schema_errors(answer: Any) -> list[str]:
    """스키마 위반 메시지 목록(경로 순). 비어 있으면 통과."""
    errors = sorted(validator().iter_errors(answer), key=lambda error: list(error.path))
    return [error.message for error in errors]


def _enum(*keys: str) -> tuple[str, ...]:
    node: Any = load_schema()["properties"]
    for key in keys:
        node = node[key]
    return tuple(node["enum"])


STATUSES: tuple[str, ...] = _enum("status")
"""answered · partial · refused"""

CAVEAT_CODES: tuple[str, ...] = tuple(load_schema()["properties"]["data_caveats"]["items"]["enum"])
"""README '알려진 한계' 코드. 답에 해당하는 것만 넣는다."""

SOURCE_FILES: tuple[str, ...] = tuple(
    load_schema()["properties"]["evidence"]["items"]["properties"]["source_file"]["enum"]
)
"""근거로 쓸 수 있는 제공 파일명(00~04)."""

UNITS: tuple[str, ...] = tuple(load_schema()["properties"]["figures"]["items"]["properties"]["unit"]["enum"])
