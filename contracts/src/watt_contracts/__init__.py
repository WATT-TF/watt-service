"""WATT? 영역 간 계약. 다른 1st-party 패키지를 import 하지 않는다.

- `watt_contracts.answer`: 06 답변 스키마, 검증기, 코드표(STATUSES·CAVEAT_CODES·SOURCE_FILES·UNITS)
- `watt_contracts.report`: 운영보고서 본문 계약 v1.0 검증기(확장 경로)
"""

from .answer import CAVEAT_CODES, SCHEMA_VERSION, SOURCE_FILES, STATUSES, UNITS, load_schema, schema_errors, schema_path
from .report import REPORT_BODY_VERSION, load_report_schema, report_body_errors

__all__ = [
    "CAVEAT_CODES",
    "REPORT_BODY_VERSION",
    "SCHEMA_VERSION",
    "SOURCE_FILES",
    "STATUSES",
    "UNITS",
    "load_report_schema",
    "load_schema",
    "report_body_errors",
    "schema_errors",
    "schema_path",
]
