"""알림 화면(A1·A2·A3) 응답 만들기. 데이터 쪽 알림 목록·상세·비교(ALERT_API.md)를 받아 화면 모양으로 바꾸는 순수 함수.
리플레이 알림은 replay_alarms.py 가 같은 칸으로 바꾸고, 정렬·검색·지표·쪽 나눔은 여기 함수를 같이 쓴다.

- 일반 모드 알림은 근거 생성(evidence_build) 한 번에 모두 생겼다: detected_at = 근거 생성 시각, updated_at = null.
- end_confirmed 는 리플레이 뷰(replay.v_alerts)와 같은 규칙: 용량 변경이거나 끝날이 공개 상한보다 앞이면 끝난 것이 확인됨.
- 알림 유형은 코드에 고정하지 않는다(효율 저하일 등 데이터 쪽이 유형을 더해도 그대로 통과).
- 처리 상태·담당자·읽음은 1차에서 없다(범위 줄이기).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from .basis import PUBLIC_UNTIL
from .catalog import AlertBundle

DETECTION_BASIS = "evidence_build"
NOTES = {"SOURCE_MISMATCH": "저장 근거 기준 불일치 · 최신 재확인 미실시"}  # 화면에 붙일 근거 기준 안내
LEVELS = ("확인 요청", "정보")  # 데이터 쪽 알림 등급(ALERT_API.md). 유형과 달리 늘지 않는다
_COMPARE_META = ("schema_version", "build_id", "generated_at", "alert_id", "type", "type_label", "level", "input_check")


@dataclass(frozen=True)
class AlarmInputError(Exception):
    status: int
    code: str
    message: str


@dataclass(frozen=True)
class AlarmFilter:
    types: tuple[str, ...] = ()
    level: str | None = None
    facility_ids: tuple[str, ...] = ()
    start: date | None = None
    end: date | None = None
    q: str | None = None

    def data_filters(self, until: date = PUBLIC_UNTIL) -> dict[str, Any]:
        """데이터 쪽 get_alert_list 필터. 기간은 발생 기간과 하루라도 겹치면 포함(데이터 쪽 규칙).
        until = 지금 시계의 공개 상한(리플레이면 가상 기준일 − 1)."""
        if self.start and self.end and self.start > self.end:
            raise AlarmInputError(422, "bad_request", "start 가 end 보다 뒤입니다")
        if (self.start and self.start > until) or (self.end and self.end > until):
            raise AlarmInputError(422, "out_of_range", f"공개 상한({until.isoformat()}) 뒤 기간입니다")
        if self.level and self.level not in LEVELS:
            raise AlarmInputError(422, "bad_request", f"level 은 {' · '.join(LEVELS)} 중 하나입니다")
        out: dict[str, Any] = {}
        if self.types:
            out["type"] = list(self.types)
        if self.level:
            out["level"] = self.level
        if self.facility_ids:
            out["facility_id"] = list(self.facility_ids)
        if self.start:
            out["start"] = self.start.isoformat()
        if self.end:
            out["end"] = self.end.isoformat()
        return out


def check_types(types: Iterable[str], rows: Iterable[Mapping[str, Any]]) -> None:
    """지금 알림에 없는 유형으로 거르면 늘 0건이라 오타(예: ZERO_VALUE)를 알아챌 수 없다. 유형 목록은 출처(적재·리플레이 세대)에서 읽는다."""
    known = {a["type"] for a in rows}
    unknown = [t for t in types if t not in known]
    if unknown:
        raise AlarmInputError(
            422,
            "bad_request",
            f"지금 알림에 없는 유형: {', '.join(unknown)} (있는 유형: {', '.join(sorted(known))})",
        )


def utc_z(value: str | None) -> str | None:
    """ISO 시각 → UTC 초 단위 '…Z'. 읽을 수 없으면 그대로."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def end_confirmed(alert_type: str, period_end: str) -> bool:
    return alert_type == "CAPACITY_CHANGE" or date.fromisoformat(period_end) < PUBLIC_UNTIL


def item(raw: Mapping[str, Any], generated_at: str | None) -> dict[str, Any]:
    """목록 항목(데이터 쪽 items[] 하나) → A2 항목."""
    period = dict(raw["period"])
    return {
        "id": raw["alert_id"],
        "type": raw["type"],
        "type_label": raw.get("type_label"),
        "level": raw.get("level"),
        "facility_id": raw.get("facility_id"),
        "facility_name": raw.get("facility_name"),
        "period": period,
        "affected_days": raw.get("affected_days"),
        "end_confirmed": end_confirmed(raw["type"], period["end"]),
        "detected_at": utc_z(generated_at),
        "detection_basis": DETECTION_BASIS,
        "updated_at": None,
    }


def ordered(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A2 항목 순서: 끝날 최근 순(같으면 시작일 최근, ID)."""
    rows.sort(key=lambda a: a["id"])
    rows.sort(key=lambda a: (a["period"]["end"], a["period"]["start"]), reverse=True)
    return rows


def items(alert_list: Mapping[str, Any]) -> list[dict[str, Any]]:
    """데이터 쪽 목록 응답 → A2 항목들(ordered 순서)."""
    return ordered([item(raw, alert_list.get("generated_at")) for raw in alert_list.get("items", [])])


def matches(alarm: Mapping[str, Any], q: str | None) -> bool:
    """q: 설비 코드·설비 이름·유형 이름·알림 ID에 들어 있으면(대소문자 무시)."""
    if not q:
        return True
    needle = q.casefold()
    fields = (alarm.get("facility_id"), alarm.get("facility_name"), alarm.get("type_label"), alarm.get("id"))
    return any(needle in str(f).casefold() for f in fields if f)


def page(rows: Sequence[dict[str, Any]], number: int, size: int) -> list[dict[str, Any]]:
    start = (number - 1) * size
    return list(rows[start : start + size])


def summary(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """A1 지표: 알림 수·유형별 수·등급별 수·알림 많은 설비(같으면 설비 ID 순, 없으면 null)."""
    rows = list(rows)
    by_facility = Counter(a["facility_id"] for a in rows if a.get("facility_id"))
    top = min(by_facility.items(), key=lambda kv: (-kv[1], kv[0])) if by_facility else None
    return {
        "total": len(rows),
        "by_type": dict(Counter(a["type"] for a in rows)),
        "by_level": dict(Counter(a["level"] for a in rows if a.get("level"))),
        "top_facility": {"facility_id": top[0], "count": top[1]} if top else None,
    }


def _strip(compare: Mapping[str, Any]) -> dict[str, Any]:
    """비교 응답에서 알림 머리와 겹치는 칸을 뺀다(build_id 는 상세 머리에 한 번만)."""
    return {k: v for k, v in compare.items() if k not in _COMPARE_META}


def detail(bundle: AlertBundle) -> dict[str, Any]:
    """A3 본문(data_basis·data_scope 제외)."""
    d = bundle.detail
    facility = d.get("facility") or {}
    head = {
        "alert_id": d["alert_id"],
        "type": d["type"],
        "type_label": d.get("type_label"),
        "level": d.get("level"),
        "facility_id": facility.get("id"),
        "facility_name": facility.get("name"),
        "period": d["period"],
        "affected_days": (d.get("summary") or {}).get("affected_days"),
    }
    same_length = _strip(bundle.same_length)
    before = next((s for s in same_length.get("segments", []) if s.get("name") == "before"), None)
    return {
        "alarm": item(head, bundle.generated_at),
        "note": NOTES.get(d["type"]),
        "facility": facility,
        "affected_dates": d.get("affected_dates", []),
        "summary": d.get("summary"),
        "observed_fact": d.get("observed_fact"),
        "comparison_text": d.get("comparison_text"),
        "next_action": d.get("next_action"),
        "detail": dict(d.get("detail") or {}),
        "daily": d.get("daily_evidence", []),
        "sources": d.get("sources", []),
        "limitations": d.get("limitations", []),
        "comparisons": {
            "before_after": _strip(bundle.before_after),
            "previous_same_length": {"window_days": same_length.get("window_days"), "segment": before},
            "peers_same_day": _strip(bundle.peers),
        },
        "recheck": None,
        "build_id": d.get("build_id"),
        "schema_version": d.get("schema_version"),
    }
