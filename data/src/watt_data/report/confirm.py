"""확인사항 절(checks) — 주간·월간 공용. 항목마다 단위가 달라 합산하지 않는다(v2 2-5).

- 알림: 서로 다른 알림 ID 수(등급별). 종료일 기준으로 다시 센 목록(`alerts.alert_items`).
- 기록 현황(records): 기록 설비·일 = 기간 안 유효 설비×날짜 행 수(0 기록 포함), 기대 설비·일 = 설비마다
  첫 기록일 이후 기간 안 날짜 수의 합(= 기록 + 행 누락). 용량 변경은 셈에 영향 없다.
- 행 누락·0 기록: 설비×날짜 수. 알림(MISSING_ROW·ZERO_GEN)과 겹친다.
- 저조일: 합계 하위 3일, 순위이며 이상 판정이 아니다.
- 효율 저하일 탐지(원인 미확인): 후보 설비-일 수. 기간에 일사 값이 하나도 없으면 미적용(0건과 구분).
- 용량 기록값 변경: 01 용량이 직전 기록과 다른 날. 사유는 판단하지 않는다.
"""

from __future__ import annotations

from . import display as dp
from .aggregate import Totals
from .alerts import AlertSnapshot, alert_items, by_level, low_efficiency_days
from .facilities import capacity_changes
from .wording import CHECK_NOTE, LOW_EFF_NAME, LOW_EFF_NOT_APPLIED


def _facility_days(pairs) -> dict:
    return {
        "facility_days": len(pairs),
        "items": [{"facility_id": f, "date": d.isoformat()} for f, d in pairs],
    }


def checks(index, states, cur: Totals, lows, snapshot: AlertSnapshot, weather) -> tuple[dict, list[dict]]:
    ids = [s.facility_id for s in states]
    items = alert_items(snapshot, ids, cur.window)
    has_irradiance = any(weather.get(d) and weather[d].irradiance is not None for d in cur.window.dates())
    if has_irradiance:
        n = low_efficiency_days(snapshot, ids, cur.window)
        low_eff = {"status": "applied", "label": f"{LOW_EFF_NAME}: 적용", "facility_days": n}
    else:
        low_eff = {
            "status": "not_applied",
            "label": f"{LOW_EFF_NAME}: {LOW_EFF_NOT_APPLIED['no_irradiance']}",
            "facility_days": None,
        }
    changes = capacity_changes(index, states, cur.window)
    section = {
        "note": CHECK_NOTE,
        "records": {"recorded": len(cur.rows), "expected": len(cur.rows) + len(cur.missing)},
        "alerts": {"by_level": by_level(items), "items": items},
        "missing_rows": _facility_days(cur.missing),
        "zero_records": _facility_days(cur.zero),
        "low_days": [
            {"date": d.isoformat(), "rank": i + 1, "generation": dp.mwh(cur.daily_kwh[d])} for i, d in enumerate(lows)
        ],
        "low_efficiency": low_eff,
        "capacity_changes": {
            "count": len(changes),
            "items": [
                {
                    "facility_id": c["facility_id"],
                    "date": c["date"].isoformat(),
                    "from": dp.kw(c["from"]),
                    "to": dp.kw(c["to"]),
                }
                for c in changes
            ],
        },
    }
    return section, items
