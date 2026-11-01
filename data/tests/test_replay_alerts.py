"""replay/alerts.py: 하루씩 공개한 01로 알림을 만들고 늘리는 규칙 (합성 입력 + 실제 데이터 회귀)."""

from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from watt_data.paths import find_data_dir
from watt_data.replay import alerts, source
from watt_data.replay.source import Facility, GenRow

A = Facility("XA-PV01", "가나 태양광", date(2024, 1, 1), date(2024, 1, 31))
B = Facility("XB-PV01", "마바 태양광", date(2024, 1, 4), date(2024, 1, 31))
ALERTS_JSON = Path(__file__).resolve().parents[1] / "evidence" / "results" / "alerts.json"


def d(n: int) -> date:
    return date(2024, 1, n)


def row(fid, n, kwh="10", capacity="100", flag="N"):
    return GenRow(fid, d(n), Decimal(kwh), Decimal(capacity), flag, Decimal(kwh))


def run(rows_by_day: dict[int, list[GenRow]], last: int, facilities=(A,)):
    """1일부터 `last`일까지 하루씩 판정. (알림ID → 최종 Span, 알림ID → 날짜 목록, 바뀐 순서)를 돌려준다."""
    state, spans, days, changes = alerts.State(), {}, {}, []
    for n in range(1, last + 1):
        rows = {r.facility_id: r for r in rows_by_day.get(n, [])}
        found = alerts.detect(d(n), facilities, rows, state)
        for c in found:
            spans[c.span.alert_id] = c.span
            days.setdefault(c.span.alert_id, []).append(c.day)
        changes += found
        state = alerts.next_state(state, d(n), rows, found)
    return spans, days, changes


def test_missing_rows_join_by_calendar_day_and_skip_out_of_period():
    rows = {1: [row("XA-PV01", 1)], 2: [row("XA-PV01", 2)], 5: [row("XA-PV01", 5), row("XB-PV01", 5)]}
    spans, days, changes = run(rows, 5, facilities=(A, B))
    assert spans["MISSING_ROW-XA-PV01-2024-01-03"] == alerts.Span(
        "MISSING_ROW-XA-PV01-2024-01-03", "MISSING_ROW", "XA-PV01", d(3), d(4), 2
    )
    assert [c.kind for c in changes if c.span.facility_id == "XA-PV01"] == ["new", "extend"]
    # XB 는 1월 4일부터 기간 → 1~3일은 누락 아님, 4일만 누락
    assert days["MISSING_ROW-XB-PV01-2024-01-04"] == [d(4)]
    assert len(spans) == 2
    last = changes[-1]
    assert (
        last.observed_fact
        == "마바 태양광(XB-PV01)의 2024-01-04 발전량 행이 제공 발전량 자료에서 확인되지 않았습니다(1일)."
    )
    assert last.next_action.endswith("원인은 확인하지 않았습니다.") and last.evidence == {"status": "missing_row"}


def test_zero_split_by_missing_day():
    rows = {1: [row("XA-PV01", 1, "0")], 3: [row("XA-PV01", 3, "0")], 4: [row("XA-PV01", 4, "0")]}
    spans, _, changes = run(rows, 4)
    assert sorted(spans) == [
        "MISSING_ROW-XA-PV01-2024-01-02",
        "ZERO_GEN-XA-PV01-2024-01-01",
        "ZERO_GEN-XA-PV01-2024-01-03",
    ]
    assert spans["ZERO_GEN-XA-PV01-2024-01-03"].days == 2
    zero = next(c for c in changes if c.span.type == "ZERO_GEN")
    assert zero.evidence["status"] == "zero" and zero.evidence["generation_kwh"] == 0


def test_unit_corrected_joins_over_missing_row_but_not_over_plain_row():
    y = "Y(÷1000)"
    rows = {
        1: [row("XA-PV01", 1, flag=y)],
        3: [row("XA-PV01", 3, flag=y)],
        4: [row("XA-PV01", 4)],
        5: [row("XA-PV01", 5, flag=y)],
    }
    spans, days, _ = run(rows, 5)
    unit = {k: v for k, v in spans.items() if v.type == "UNIT_CORRECTED"}
    assert sorted(unit) == ["UNIT_CORRECTED-XA-PV01-2024-01-01", "UNIT_CORRECTED-XA-PV01-2024-01-05"]
    first = unit["UNIT_CORRECTED-XA-PV01-2024-01-01"]
    assert (first.start, first.end, first.days) == (d(1), d(3), 2)  # 2일은 행 없음(알림 날짜에 넣지 않음)
    assert days["UNIT_CORRECTED-XA-PV01-2024-01-01"] == [d(1), d(3)]


def test_capacity_change_against_previous_row():
    rows = {1: [row("XA-PV01", 1)], 2: [row("XA-PV01", 2, capacity="100.5")], 4: [row("XA-PV01", 4, capacity="99")]}
    spans, _, changes = run(rows, 4)
    cap = [c for c in changes if c.span.type == "CAPACITY_CHANGE"]
    assert [c.span.alert_id for c in cap] == [
        "CAPACITY_CHANGE-XA-PV01-2024-01-02",
        "CAPACITY_CHANGE-XA-PV01-2024-01-04",
    ]
    assert cap[0].detail == {"from_kw": 100, "to_kw": 100.5, "previous_row_date": "2024-01-01"}
    assert "직전 기록일" not in cap[0].observed_fact
    assert "직전 기록일은 2024-01-02" in cap[1].observed_fact  # 3일 행 없음 → 이전 기록 대비
    assert cap[1].evidence["previous_capacity_kw"] == 100.5
    assert all(s.days == 1 for s in spans.values() if s.type == "CAPACITY_CHANGE")


def test_state_from_db_shape_continues_alert():
    """DB에서 읽은 상태(가장 최근 알림·직전 행)로 시작해도 같은 알림이 늘어난다(진행 재개)."""
    prev = alerts.Span("MISSING_ROW-XA-PV01-2024-01-03", "MISSING_ROW", "XA-PV01", d(3), d(4), 2)
    state = alerts.State({("MISSING_ROW", "XA-PV01"): prev}, {"XA-PV01": alerts.LastRow(d(2), Decimal("100"))})
    (change,) = alerts.detect(d(5), [A], {}, state)
    assert (change.kind, change.span.alert_id, change.span.end, change.span.days) == ("extend", prev.alert_id, d(5), 3)


def test_jnum():
    assert alerts.jnum(Decimal("937.95")) == 937.95
    assert alerts.jnum(Decimal("525")) == 525
    assert alerts.jnum(Decimal("0.12345678901234567890")) == "0.12345678901234567890"
    assert alerts.jnum(None) is None


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_full_replay_matches_evidence_alerts():
    """끝까지 하루씩 진행한 알림 = 근거표 알림(SOURCE_MISMATCH 제외)의 ID·기간·일수·해당일자.

    효율 저하일은 detail(대표 비율·caveat·직전 알림·같은 날 설비·날짜별 근거)과 판정 상태 파일까지 같다.
    """
    from watt_data.evidence import low_efficiency as le
    from watt_data.evidence import low_efficiency_alert as lea

    provided = source.load()
    state, spans, days, details, judged = alerts.State(), {}, {}, {}, []
    day = provided.first_day
    while day <= provided.last_day:
        rows, weather = provided.gen_rows(day), provided.weather(day)
        judged += alerts.judge_low_efficiency(day, provided.facilities, rows, state, weather)
        found = alerts.detect(day, provided.facilities, rows, state, weather)
        for c in found:
            spans[c.span.alert_id] = c.span
            days.setdefault(c.span.alert_id, []).append(day.isoformat())
            if c.span.type == le.TYPE_CODE:
                details[c.span.alert_id] = c.detail
        state = alerts.next_state(state, day, rows, found, weather)
        day += timedelta(days=1)
    items = json.loads(ALERTS_JSON.read_text(encoding="utf-8"))
    static = {
        a["알림ID"]: (a["시작"], a["종료"], a["일수"], a["해당일자"])
        for a in items
        if a["유형코드"] != "SOURCE_MISMATCH"
    }
    assert {k: (str(s.start), str(s.end), s.days, days[k]) for k, s in spans.items()} == static
    assert details == {a["알림ID"]: a["detail"] for a in items if a["유형코드"] == le.TYPE_CODE}
    assert len(details) == 10
    status_file = ALERTS_JSON.parent / "low_efficiency_status.jsonl"
    want = sorted(
        (
            {k: v for k, v in json.loads(line).items() if k != "build_id"}
            for line in status_file.read_text().splitlines()
        ),
        key=lambda r: (r["facility_id"], r["date"]),
    )
    assert sorted((lea.status_record(j) for j in judged), key=lambda r: (r["facility_id"], r["date"])) == want


# ---------- 효율 저하일 (DEC-20261031-02, 판정 함수는 evidence/low_efficiency) ----------


def test_low_efficiency_new_extend_prior_and_same_day():
    from watt_data.evidence import low_efficiency as le

    clear = le.Weather(Decimal(1), Decimal(0), Decimal(20))
    state = alerts.State()
    seen = {}
    for n in range(1, 21):  # 1~20일: 평소 효율 0.5(1000 kWh)
        day = d(n)
        rows = {f.facility_id: row(f.facility_id, n, kwh="1000") for f in (A, B) if f.in_period(day)}
        if n == 17:
            rows.pop("XA-PV01")  # 17일 XA 행 누락 → MISSING_ROW
        if n in (19, 20):  # 19·20일 XA·XB 모두 효율 저하
            rows = {fid: row(fid, n, kwh="200") for fid in rows}
        found = alerts.detect(day, (A, B), rows, state, clear)
        seen.update({c.span.alert_id: c for c in found})
        state = alerts.next_state(state, day, rows, found, clear)
    a = seen["LOW_EFFICIENCY-XA-PV01-2024-01-19"]
    assert (a.kind, a.span.days, a.span.end) == ("extend", 2, d(20))
    assert a.detail["prior_alerts"] == [
        {"alert_id": "MISSING_ROW-XA-PV01-2024-01-17", "start": "2024-01-17", "end": "2024-01-17"}
    ]
    assert a.detail["same_day_facilities"] == ["XB-PV01"]
    assert [x["date"] for x in a.detail["daily"]] == ["2024-01-19", "2024-01-20"]
    assert a.observed_fact.startswith("가나 태양광(XA-PV01)의 2024-01-19~2024-01-20(2일)")
    assert "같은 날 마바 태양광(XB-PV01)도 이 기준에 해당했습니다." in a.detail["comparison_text"]
    assert a.evidence == a.detail["daily"][-1]
    assert alerts.TYPES["LOW_EFFICIENCY"].level == "확인 요청"


def test_low_efficiency_without_weather_is_not_judged():
    state = alerts.State()
    for n in range(1, 21):
        rows = {"XA-PV01": row("XA-PV01", n, kwh="1000" if n < 20 else "100")}
        found = alerts.detect(d(n), (A,), rows, state)  # 기상 없음 → 판정하지 않음
        assert not [c for c in found if c.span.type == "LOW_EFFICIENCY"]
        state = alerts.next_state(state, d(n), rows, found)
    assert state.efficiency == {"XA-PV01": {}}
