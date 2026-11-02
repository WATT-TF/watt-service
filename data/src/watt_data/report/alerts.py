"""보고서 확인사항의 알림 목록 — 알림-날짜 행을 받아 **보고서 종료일 기준**으로 다시 센다.

리플레이 알림은 진행하면서 끝날·일수가 늘어난다(`replay.alerts`가 덮어쓴다). 과거 보고서에 지금 값을 쓰면
종료일 뒤 날짜가 섞이므로, 알림-날짜(`replay.v_alert_days` 등)에서 종료일 이하 날짜만 다시 센다.
DB에서 읽는 일은 호출 쪽(be·`watt_data.db.repository`)이 하고, 여기는 받은 행만 다룬다(순수 함수).

- 대상: 보고서 설비의 알림 중 기간과 겹치는 날이 하루라도 있는 것.
- start·end·days_total: 종료일 이하 날짜만으로 다시 센다. days_in_period: 기간 안 날짜 수.
- SOURCE_MISMATCH(일별 실적 API 대조)는 외부 데이터라 받지 않는다(어채은 결정 11/01, 계약 alert_item).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Literal

from .period import Window
from .wording import ALERT_TYPES

# 보고서가 받는 알림 규칙의 버전(AlertSnapshot.rule_version). 알림 5유형(효율 저하일 규칙 v1 포함), 외부 데이터 대조 없음.
# 리플레이·비상 경로(monitoring) 모두 같은 판정 함수를 쓰므로 하나만 둔다. 알림 판정 규칙이 바뀌면 올린다.
# 적재 build_id는 쓰지 않는다: 비상 경로는 load_id가 고유 키에 이미 있고, 리플레이에는 build_id가 없다.
# 이 값은 알림을 "읽는" 코드의 상수다. 규칙을 올릴 때는 리플레이 reset과 근거 재생성·재적재를 함께 해야
# 옛 알림에 새 버전이 붙지 않는다. 비상 경로 적재본이 이 규칙으로 만들어졌는지는
# watt_data.db.repository.monitoring_load_supports_report()로 확인한다.
ALERT_RULE_VERSION = "alert-rule-1.0"


@dataclass(frozen=True)
class AlertDay:
    alert_id: str
    type: str
    facility_id: str
    day: date


@dataclass(frozen=True)
class AlertSnapshot:
    """한 요청 안에서 고정한 알림 출처(리플레이 세대 또는 비상 경로 load_id)와 알림-날짜 행."""

    source: Literal["monitoring", "replay"]
    load_id: str | None
    replay_generation: int | None
    rule_version: str
    days: tuple[AlertDay, ...]

    def __post_init__(self) -> None:
        bad = sorted({d.type for d in self.days if d.type not in ALERT_TYPES})
        if bad:
            raise ValueError(f"보고서가 받지 않는 알림 유형: {bad}")
        if (self.source == "replay") != (self.replay_generation is not None):
            raise ValueError("리플레이 출처는 replay_generation이 있어야 하고, 비상 경로는 없어야 한다")

    def basis(self) -> dict:
        return {
            "source": self.source,
            "load_id": self.load_id,
            "replay_generation": self.replay_generation,
            "rule_version": self.rule_version,
            "external_data": False,
        }


def alert_items(snapshot: AlertSnapshot, facility_ids: Iterable[str], window: Window) -> list[dict]:
    """계약 `alert_item` 목록(종료일 기준). 등급 → 시작일 → 설비 → ID 순."""
    wanted = set(facility_ids)
    by_alert: dict[str, list[AlertDay]] = defaultdict(list)
    for row in snapshot.days:
        if row.facility_id in wanted and row.day <= window.end:
            by_alert[row.alert_id].append(row)
    items = []
    for alert_id, rows in by_alert.items():
        kinds = {(r.type, r.facility_id) for r in rows}
        if len(kinds) != 1:
            raise ValueError(f"알림 하나에 유형·설비가 둘 이상: {alert_id}")
        in_period = {r.day for r in rows if window.contains(r.day)}
        if not in_period:
            continue
        kind, facility_id = next(iter(kinds))
        label, level = ALERT_TYPES[kind]
        days = sorted({r.day for r in rows})
        items.append(
            {
                "alert_id": alert_id,
                "type": kind,
                "type_label": label,
                "level": level,
                "facility_id": facility_id,
                "start": days[0].isoformat(),
                "end": days[-1].isoformat(),
                "days_in_period": len(in_period),
                "days_total": len(days),
            }
        )
    order = {"확인 요청": 0, "정보": 1}
    return sorted(items, key=lambda a: (order[a["level"]], a["start"], a["facility_id"], a["alert_id"]))


def by_level(items: Iterable[dict]) -> dict[str, int]:
    rows = list(items)
    return {"확인 요청": sum(a["level"] == "확인 요청" for a in rows), "정보": sum(a["level"] == "정보" for a in rows)}


def low_efficiency_days(snapshot: AlertSnapshot, facility_ids: Iterable[str], window: Window) -> int:
    """기간 안 효율 저하일 후보 설비-일 수(알림 수가 아니다, v2 2-5)."""
    wanted = set(facility_ids)
    return len(
        {
            (r.facility_id, r.day)
            for r in snapshot.days
            if r.type == "LOW_EFFICIENCY" and r.facility_id in wanted and window.contains(r.day)
        }
    )
