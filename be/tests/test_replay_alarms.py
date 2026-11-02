"""리플레이 알림 → 알림 화면 칸 변환(순수 함수): 항목·거르기·상세 일별 근거·세대 확인. 합성 알림만 쓴다."""

from datetime import UTC, date, datetime

import pytest

from watt_be import replay_alarms
from watt_be.alarms import AlarmFilter
from watt_be.catalog import AlertNotFound
from watt_be.replay_alarms import ReplayAlert, ReplayAlertDay
from watt_be.report_alerts import ReplayGenerationChanged

T = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


def alert(alert_id="ZERO_GEN-XA-PV01-2025-01-05", type_="ZERO_GEN", fid="XA-PV01", start=date(2025, 1, 5),
          end=date(2025, 1, 7), level="확인 요청", **kw):  # fmt: skip
    fields = {"generation": 3, "alert_id": alert_id, "type": type_, "type_label": "합성 유형", "level": level,
              "facility_id": fid, "facility_name": f"합성 {fid}", "period_start": start, "period_end": end,
              "affected_days": (end - start).days + 1, "end_confirmed": True, "observed_fact": "합성 사실",
              "next_action": "합성 안내", "cause_status": "원인 미확인", "detected_at": T,
              "detection_basis": "replay_advance"}  # fmt: skip
    return ReplayAlert(**{**fields, **kw})


def test_item_uses_view_values():
    out = replay_alarms.item(alert(end_confirmed=False, updated_at=T))
    assert out["id"] == "ZERO_GEN-XA-PV01-2025-01-05" and out["period"] == {"start": "2025-01-05", "end": "2025-01-07"}
    assert out["end_confirmed"] is False and out["detection_basis"] == "replay_advance"
    assert out["detected_at"] == "2026-01-02T03:04:05Z" and out["updated_at"] == "2026-01-02T03:04:05Z"
    assert replay_alarms.item(alert(detected_at=None))["detected_at"] is None


def test_items_are_ordered_like_normal_mode():
    rows = [alert("A-1", end=date(2025, 1, 6)), alert("A-2", end=date(2025, 1, 9)), alert("A-3", end=date(2025, 1, 6))]
    assert [a["id"] for a in replay_alarms.items(rows)] == ["A-2", "A-1", "A-3"]


@pytest.mark.parametrize(
    ("flt", "hit"),
    [
        (AlarmFilter(), True),
        (AlarmFilter(types=("ZERO_GEN",)), True),
        (AlarmFilter(types=("MISSING_ROW",)), False),
        (AlarmFilter(level="정보"), False),
        (AlarmFilter(facility_ids=("XB-PV02",)), False),
        (AlarmFilter(start=date(2025, 1, 7)), True),  # 끝날과 하루 겹침
        (AlarmFilter(start=date(2025, 1, 8)), False),
        (AlarmFilter(end=date(2025, 1, 5)), True),  # 시작일과 하루 겹침
        (AlarmFilter(end=date(2025, 1, 4)), False),
        (AlarmFilter(q="xa-pv"), True),
        (AlarmFilter(q="없는말"), False),
    ],
)
def test_selected_follows_list_filter_rules(flt, hit):
    assert replay_alarms.selected(replay_alarms.item(alert()), flt) is hit


def test_detail_maps_daily_evidence_and_hides_comparisons():
    days = [ReplayAlertDay(3, date(2025, 1, 5), {"status": "zero", "generation_kwh": 0, "raw_generation_kwh": 0,
                                                 "capacity_kw": 500, "unit_flag": "N"}),
            ReplayAlertDay(3, date(2025, 1, 6), {"status": "missing_row"}),
            ReplayAlertDay(3, date(2025, 1, 7), {"status": "새코드"})]  # fmt: skip
    body = replay_alarms.detail(alert(detail={"comparison_text": "합성 비교"}), days)
    assert body["affected_dates"] == ["2025-01-05", "2025-01-06", "2025-01-07"]
    assert body["daily"][0] == {"date": "2025-01-05", "provided": {"status": "0값", "generation_kwh": 0,
                                                                   "raw_generation": 0, "capacity_kw": 500}}  # fmt: skip
    assert body["summary"] == {"affected_days": 3, "provided_status_counts": {"0값": 1, "행 없음": 1, "새코드": 1},
                               "cause_status": "원인 미확인"}  # fmt: skip
    assert body["comparison_text"] == "합성 비교" and body["sources"] == [] and body["note"] is None
    assert body["comparisons"]["before_after"] == {} and body["comparisons"]["peers_same_day"] == {}
    assert body["comparisons"]["previous_same_length"] == {"window_days": None, "segment": None}
    assert body["recheck"] is None and body["limitations"]


def test_detail_day_without_status_keeps_date_only():
    """효율 저하일 근거처럼 제공 01 상태가 없는 날은 상태 칸을 비운다(지어내지 않음)."""
    body = replay_alarms.detail(alert(type_="LOW_EFFICIENCY"), [ReplayAlertDay(3, date(2025, 1, 5), {"ratio": 0.5})])
    assert body["daily"] == [{"date": "2025-01-05", "provided": {}}]
    assert body["summary"]["provided_status_counts"] == {}


def test_generation_check_and_find():
    replay_alarms.check_generation([3, 3], 3)
    with pytest.raises(ReplayGenerationChanged):
        replay_alarms.check_generation([3, 4], 3)
    assert replay_alarms.find([alert()], "ZERO_GEN-XA-PV01-2025-01-05").type == "ZERO_GEN"
    with pytest.raises(AlertNotFound):
        replay_alarms.find([alert()], "없음")
