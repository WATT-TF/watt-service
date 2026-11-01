"""운영보고서 본문(app.documents.body) 계약 v1.0.

원본은 data가 만든 `docs/guides/운영보고서_BE전달/contract/report_body.schema.json`이다. `docs/`는 서버 이미지에 들어가지
않아서 be가 저장 전에 다시 검증할 수 있게 같은 파일을 여기에 둔다. 두 파일이 같은지는 테스트가 본다.
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

REPORT_BODY_VERSION = "1.0"
_SCHEMA_RESOURCE = files("watt_contracts") / "schemas" / "report_body.schema.json"


@lru_cache(maxsize=1)
def load_report_schema() -> dict[str, Any]:
    return json.loads(_SCHEMA_RESOURCE.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    return Draft202012Validator(load_report_schema(), format_checker=FormatChecker())


def report_body_errors(body: Any) -> list[str]:
    """스키마 위반 메시지 목록(경로 순, `경로: 메시지`). 비어 있으면 통과."""
    errors = sorted(_validator().iter_errors(body), key=lambda error: list(map(str, error.path)))
    return [f"{'/'.join(map(str, error.path)) or '(본문)'}: {error.message}" for error in errors]
