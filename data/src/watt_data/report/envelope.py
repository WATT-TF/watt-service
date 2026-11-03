"""본문 머리·근거·검증 묶음 — 주간·월간 공용(계약 v1.0 schema_version·kind·period·facilities·sections·basis·verification).

고유 키(report_key)는 계약 `validate_examples.py`의 참고 구현과 같은 항목·방식이다(정렬 JSON의 sha256).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta, timezone

from .alerts import AlertSnapshot
from .facilities import FacilityState
from .inputs import ReportData
from .period import Window
from .verify import csv_hash, future_data_block

SCHEMA_VERSION = "1.0"
CALC_VERSION = "report-calc-1.0"
TEMPLATE_VERSION = "report-tpl-0.1"
ALWAYS = ["summary", "header_basis", "checks", "basis_detail", "limits", "sources"]
KST = timezone(timedelta(hours=9))
DUPLICATE_KEY = {
    "check": "duplicate_key",
    "label": "동시 생성 중복(고유 키)",
    "result": "not_run",
    "detail": {"reason": "be 저장 단계에서 판정"},
}


def report_key(kind: str, period_start: str, facility_ids, sections, files: dict, alerts: dict, versions: dict) -> str:
    """자동 보고서 고유 키(정렬 JSON의 sha256)."""
    key = {
        "report_kind": kind,
        "period_start": period_start,
        "facility_ids": sorted(set(facility_ids)),
        "sections": sorted(set(sections)),
        "calc_file_sha256": dict(sorted(files.items())),
        "alert_load_id": alerts["load_id"],
        "replay_generation": alerts["replay_generation"],
        "versions": {k: versions[k] for k in ("calc", "alert_rule", "body_schema")},
    }
    canon = json.dumps(key, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Request:
    """검사를 마친 요청."""

    kind: str
    window: Window
    chosen: list[str]  # 켠 절(끌 수 있는 절 중)
    applicable: tuple[str, ...]  # 그 종류에서 끌 수 있는 절
    mode: str
    data_until: date
    alerts: AlertSnapshot
    generated_at: str
    template_version: str


def place(states: Sequence[FacilityState]) -> str:
    hqs = {s.hq for s in states}
    return "·".join(h for h in ("보령", "신보령") if h in hqs)


def header(req: Request, states: Sequence[FacilityState], files: dict[str, str]) -> dict:
    ids = [s.facility_id for s in states]
    start = req.window.start.isoformat()
    alert_basis = req.alerts.basis()
    versions = {
        "calc": CALC_VERSION,
        "alert_rule": req.alerts.rule_version,
        "body_schema": SCHEMA_VERSION,
        "template": req.template_version,
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": req.kind,
        "period": {"start": start, "end": req.window.end.isoformat(), "days": req.window.days},
        "facilities": {
            "rule": "first_record_on_or_before_end",
            "ids": ids,
            "count": len(ids),
            "label": f"{len(ids)}기(종료일까지 기록 확인)",
        },
        "sections": {
            "included": list(req.chosen),
            "excluded": [s for s in req.applicable if s not in req.chosen],
            "always": list(ALWAYS),
        },
        "basis": {
            "mode": req.mode,
            "data_until": req.data_until.isoformat(),
            "generated_at": req.generated_at,
            "calc_files": files,
            "alerts": alert_basis,
            "versions": versions,
            "report_key": report_key(req.kind, start, ids, req.chosen, files, alert_basis, versions),
        },
    }


def verification(checked: list[dict], aggregate: dict, data: ReportData, req: Request, files: dict) -> list[dict]:
    """검증 3단계(앞 두 단계는 본문 전에 돈 결과) + 해시 대조·미래 자료 차단 + 고유 키(be 몫)."""
    return [
        *checked,
        aggregate,
        csv_hash(data, list(files)),
        future_data_block(data, req.window.end, req.data_until),
        dict(DUPLICATE_KEY),
    ]
