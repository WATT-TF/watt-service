"""WATT? 영역 간 계약. 다른 1st-party 패키지를 import 하지 않는다.

- `watt_contracts.answer`: 06 답변 스키마, 검증기, 코드표(STATUSES·CAVEAT_CODES·SOURCE_FILES·UNITS)
"""

from .answer import CAVEAT_CODES, SCHEMA_VERSION, SOURCE_FILES, STATUSES, UNITS, load_schema, schema_errors, schema_path

__all__ = [
    "CAVEAT_CODES",
    "SCHEMA_VERSION",
    "SOURCE_FILES",
    "STATUSES",
    "UNITS",
    "load_schema",
    "schema_errors",
    "schema_path",
]
