"""운영보고서 본문(계약 v1.0, `docs/guides/운영보고서_BE전달/`) — 확장 경로.

be가 `build_report_body`를 부르고, 받은 본문을 계약 스키마로 다시 검증해 저장한다.
채점 경로(`watt_data.query` 도구·선언)는 읽기만 하고 바꾸지 않는다.
"""

from .alerts import ALERT_RULE_VERSION, AlertDay, AlertSnapshot
from .body import build_report_body
from .errors import ReportCheckFailed, ReportRequestError

__all__ = [
    "ALERT_RULE_VERSION",
    "AlertDay",
    "AlertSnapshot",
    "ReportCheckFailed",
    "ReportRequestError",
    "build_report_body",
]
