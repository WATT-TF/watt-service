"""알림 응답 순수 함수: 항목 변환·정렬·검색·쪽 나눔·지표·상세 조립·필터 검사. 합성 알림만 쓴다."""

from datetime import date, timedelta

import pytest

from watt_be import alarms
from watt_be.alarms import AlarmFilter, AlarmInputError
from watt_be.basis import PUBLIC_UNTIL
from watt_be.catalog import AlertBundle

GEN = "2026-01-02T03:04:05.678+00:00"


def raw(alert_id, type_="ZERO_GEN", fid="XA-PV01", start="2025-01-05", end="2025-01-07", level="확인 요청"):
    return {"alert_id": alert_id, "type": type_, "type_label": f"{type_} 이름", "level": level, "facility_id": fid,
            "facility_name": f"합성 {fid}", "period": {"start": start, "end": end}, "affected_days": 3,
            "evidence_collected_at": []}  # fmt: skip


def test_item_fills_normal_mode_fields():
    out = alarms.item(raw("Z-1"), GEN)
    assert out["id"] == "Z-1" and out["facility_name"] == "합성 XA-PV01" and out["affected_days"] == 3
    assert out["detected_at"] == "2026-01-02T03:04:05Z" and out["detection_basis"] == "evidence_build"
    assert out["updated_at"] is None and out["end_confirmed"] is True
    assert "evidence_collected_at" not in out


def test_end_confirmed_waits_for_next_day_except_capacity_change():
    last = PUBLIC_UNTIL.isoformat()
    assert alarms.end_confirmed("ZERO_GEN", last) is False  # 다음 날이 아직 공개 전
    assert alarms.end_confirmed("ZERO_GEN", (PUBLIC_UNTIL - timedelta(days=1)).isoformat()) is True
    assert alarms.end_confirmed("CAPACITY_CHANGE", last) is True


def test_items_sorted_by_end_then_start_desc_and_unknown_type_passes():
    data = {"generated_at": GEN, "items": [
        raw("A", end="2025-01-07"), raw("B", start="2025-01-06", end="2025-02-01"),
        raw("C", start="2025-01-01", end="2025-02-01"), raw("D", type_="NEW_KIND", end="2025-03-01")]}  # fmt: skip
    assert [a["id"] for a in alarms.items(data)] == ["D", "B", "C", "A"]


@pytest.mark.parametrize(
    ("q", "hit"), [(None, True), ("xa-pv", True), ("합성", True), ("이름", True), ("Z-1", True), ("YB", False)]
)
def test_matches_facility_name_type_label_or_id(q, hit):
    assert alarms.matches(alarms.item(raw("Z-1"), GEN), q) is hit


def test_page_slices():
    rows = [{"n": n} for n in range(25)]
    assert alarms.page(rows, 3, 10) == [{"n": n} for n in range(20, 25)] and alarms.page(rows, 4, 10) == []


def test_summary_counts_and_top_facility_tie_breaks_by_id():
    rows = [alarms.item(raw(str(n), type_=t, fid=f, level=lv), GEN) for n, (t, f, lv) in enumerate([
        ("ZERO_GEN", "XB-PV02", "확인 요청"), ("ZERO_GEN", "XA-PV01", "확인 요청"), ("UNIT", "XA-PV01", "정보"),
        ("UNIT", "XB-PV02", "정보")])]  # fmt: skip
    out = alarms.summary(rows)
    assert out == {"total": 4, "by_type": {"ZERO_GEN": 2, "UNIT": 2}, "by_level": {"확인 요청": 2, "정보": 2},
                   "top_facility": {"facility_id": "XA-PV01", "count": 2}}  # fmt: skip
    assert alarms.summary([])["top_facility"] is None


def test_filter_to_data_keys_and_checks():
    flt = AlarmFilter(("ZERO_GEN",), "정보", ("XA-PV01",), date(2025, 1, 1), date(2025, 1, 31), "q는 be가")
    assert flt.data_filters() == {"type": ["ZERO_GEN"], "level": "정보", "facility_id": ["XA-PV01"],
                                  "start": "2025-01-01", "end": "2025-01-31"}  # fmt: skip
    assert AlarmFilter().data_filters() == {}
    with pytest.raises(AlarmInputError) as exc:
        AlarmFilter(start=date(2025, 2, 1), end=date(2025, 1, 1)).data_filters()
    assert exc.value.code == "bad_request"
    with pytest.raises(AlarmInputError) as exc:
        AlarmFilter(end=PUBLIC_UNTIL + timedelta(days=1)).data_filters()
    assert exc.value.code == "out_of_range"


def _compare(*segments):
    meta = {"schema_version": "x/0.1", "build_id": "b", "generated_at": GEN, "alert_id": "Z-1", "type": "ZERO_GEN",
            "type_label": "t", "level": "l", "input_check": {}}  # fmt: skip
    return {**meta, "window_days": len(segments), "segments": list(segments), "limitations": ["합성 한계"]}


def test_detail_assembles_head_daily_and_three_comparisons():
    detail = {"schema_version": "alert_detail/0.1", "build_id": "b1", "generated_at": GEN, "alert_id": "SOURCE_MISMATCH-X",
              "type": "SOURCE_MISMATCH", "type_label": "값 다름", "level": "확인 요청",
              "facility": {"id": "XA-PV01", "name": "합성 1호"}, "period": {"start": "2025-01-05", "end": "2025-01-07"},
              "affected_dates": ["2025-01-05"], "summary": {"affected_days": 1}, "observed_fact": "사실",
              "comparison_text": "비교", "next_action": "다음", "daily_evidence": [{"date": "2025-01-05"}],
              "sources": [{"source": "s"}], "limitations": ["한계"]}  # fmt: skip
    before = {"name": "before", "start": "2025-01-02", "end": "2025-01-04"}
    bundle = AlertBundle("load-x", GEN, detail, _compare(before), _compare(before, {"name": "event"}),
                         {"schema_version": "f/0.1", "build_id": "b", "facilities": [1, 2], "by_date": []})  # fmt: skip
    out = alarms.detail(bundle)
    assert out["alarm"]["id"] == "SOURCE_MISMATCH-X" and out["alarm"]["facility_name"] == "합성 1호"
    assert out["alarm"]["affected_days"] == 1 and out["note"].startswith("저장 근거 기준")
    assert out["daily"] == [{"date": "2025-01-05"}] and out["recheck"] is None and out["build_id"] == "b1"
    cmp = out["comparisons"]
    assert "build_id" not in cmp["before_after"] and cmp["before_after"]["segments"] == [before]
    assert cmp["previous_same_length"] == {"window_days": 2, "segment": before}
    assert cmp["peers_same_day"] == {"facilities": [1, 2], "by_date": []}
    assert out["detail"] == {}  # 유형별 추가 값이 없는 유형


def test_detail_passes_type_specific_values():
    extra = {"rule_version": "v1", "representative_ratio": 0.42, "data_caveats": []}
    bundle = AlertBundle("load-x", GEN, {"alert_id": "NEW_KIND-XA-PV01-1", "type": "NEW_KIND",
                                          "period": {"start": "2025-01-05", "end": "2025-01-05"}, "detail": extra},
                         _compare({"name": "before"}), _compare({"name": "before"}), {})  # fmt: skip
    assert alarms.detail(bundle)["detail"] == extra  # 데이터 쪽 키를 그대로 넘긴다


def test_level_must_be_known():
    with pytest.raises(AlarmInputError) as err:
        AlarmFilter(level="check").data_filters()
    assert err.value.status == 422
    assert AlarmFilter(level="정보").data_filters() == {"level": "정보"}


def test_check_types_uses_types_in_current_load():
    rows = [{"type": "ZERO_GEN"}, {"type": "NEW_KIND"}]
    alarms.check_types(("NEW_KIND",), rows)  # 코드에 없는 유형이라도 적재에 있으면 통과
    with pytest.raises(AlarmInputError) as err:
        alarms.check_types(("ZERO_GEN", "ZERO_VALUE"), rows)
    assert err.value.status == 422 and "ZERO_VALUE" in err.value.message
