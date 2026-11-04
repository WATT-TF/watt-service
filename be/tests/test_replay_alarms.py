"""리플레이 알림 → 알림 화면 칸 변환(순수 함수): 항목·거르기·상세 일별 근거·세대 확인. 합성 알림만 쓴다."""

from contextlib import contextmanager
from datetime import UTC, date, datetime

import pytest

from watt_be import replay_alarms
from watt_be.alarms import AlarmFilter
from watt_be.catalog import AlertNotFound
from watt_be.replay_alarms import ReplayAlert, ReplayAlertDay, ReplayComparisons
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


PU = date(2025, 1, 10)
# 데이터 쪽 비교 결과 모양(합성). 숫자 검증은 data 시험이 하고, be 는 그대로 넘기는지만 본다
CMP = {
    "before_after": {"window_days": 7, "segments": [{"name": "after", "calendar_days": 0, "unpublished_days": 7}]},
    "previous_same_length": {"window_days": 3, "segment": {"name": "before", "calendar_days": 3}},
    "peers_same_day": {"facilities": [{"facility_id": "XB-PV02", "valid_to": None}]},
}


def comparisons(generation=3, public_until=PU, **kw):
    return ReplayComparisons(generation, public_until, {**CMP, **kw})


def test_detail_maps_daily_evidence_and_passes_comparisons():
    days = [ReplayAlertDay(3, date(2025, 1, 5), {"status": "zero", "generation_kwh": 0, "raw_generation_kwh": 0,
                                                 "capacity_kw": 500, "unit_flag": "N"}),
            ReplayAlertDay(3, date(2025, 1, 6), {"status": "missing_row"}),
            ReplayAlertDay(3, date(2025, 1, 7), {"status": "새코드"})]  # fmt: skip
    body = replay_alarms.detail(alert(detail={"comparison_text": "합성 비교"}), days, comparisons())
    assert body["affected_dates"] == ["2025-01-05", "2025-01-06", "2025-01-07"]
    assert body["daily"][0] == {"date": "2025-01-05", "provided": {"status": "0값", "generation_kwh": 0,
                                                                   "raw_generation": 0, "capacity_kw": 500}}  # fmt: skip
    assert body["summary"] == {"affected_days": 3, "provided_status_counts": {"0값": 1, "행 없음": 1, "새코드": 1},
                               "cause_status": "원인 미확인"}  # fmt: skip
    assert body["comparison_text"] == "합성 비교" and body["sources"] == [] and body["note"] is None
    assert body["comparisons"] == CMP and body["recheck"] is None and body["limitations"] == []


def test_detail_keeps_only_comparison_keys():
    """데이터 결과의 다른 칸(세대·상한·load_id 등)은 comparisons 에 넣지 않는다."""
    body = replay_alarms.detail(alert(), [], comparisons(load_id="L1"))
    assert set(body["comparisons"]) == {"before_after", "previous_same_length", "peers_same_day"}


def test_detail_day_without_status_keeps_date_only():
    """효율 저하일 근거처럼 제공 01 상태가 없는 날은 상태 칸을 비운다(지어내지 않음)."""
    days = [ReplayAlertDay(3, date(2025, 1, 5), {"ratio": 0.5})]
    body = replay_alarms.detail(alert(type_="LOW_EFFICIENCY"), days, comparisons())
    assert body["daily"] == [{"date": "2025-01-05", "provided": {}}]
    assert body["summary"]["provided_status_counts"] == {}


def test_generation_check_and_find():
    replay_alarms.check_generation([3, 3], 3)
    with pytest.raises(ReplayGenerationChanged):
        replay_alarms.check_generation([3, 4], 3)
    assert replay_alarms.find([alert()], "ZERO_GEN-XA-PV01-2025-01-05").type == "ZERO_GEN"
    with pytest.raises(AlertNotFound):
        replay_alarms.find([alert()], "없음")


def test_comparisons_check_generation_and_public_until():
    """비교를 만든 시점의 세대·공개 상한이 요청 시계와 둘 다 같아야 한다(advance 는 상한만 옮긴다)."""
    replay_alarms.check_comparisons(comparisons(), 3, PU)
    with pytest.raises(ReplayGenerationChanged, match="세대"):
        replay_alarms.check_comparisons(comparisons(generation=4), 3, PU)
    with pytest.raises(ReplayGenerationChanged, match="공개 상한 2025-01-10 → 2025-01-11"):
        replay_alarms.check_comparisons(comparisons(public_until=date(2025, 1, 11)), 3, PU)


def test_pg_source_calls_data_function_and_keeps_comparison_keys(monkeypatch):
    calls = []

    @contextmanager
    def fake_connect(db):
        yield "conn"

    def fake_compare(conn, alert_id):
        calls.append((conn, alert_id))
        return {"generation": 3, "as_of_date": date(2025, 1, 11), "public_until": PU, "load_id": "L1", **CMP}

    monkeypatch.setattr(replay_alarms, "connect", fake_connect)
    monkeypatch.setattr(replay_alarms.repository, "get_replay_alert_comparisons", fake_compare)
    out = replay_alarms.PgReplayAlarms(None).comparisons("A-1")
    assert calls == [("conn", "A-1")] and out == comparisons()
