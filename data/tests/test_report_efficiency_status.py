"""보고서 확인사항의 효율 저하일 적용 여부(`efficiency_status`) — 미적용과 0건을 구분한다(v2 2-5).

합성: `report_month_dir`(전운량 2024-03부터, 맑은 날·일사 있음), `report_dir`(강수 1.5mm라 맑은 날 없음). 값은 지어낸 값.
실제 데이터(needs_data): 모든 완결 주·월에서 판정 함수 후보 수 = 그 기간 효율 저하일 알림 날짜 수(값은 적지 않음).
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from watt_data.paths import find_data_dir
from watt_data.report import AlertDay, AlertSnapshot, build_report_body
from watt_data.report.alerts import low_efficiency_days
from watt_data.report.efficiency_status import judge_period
from watt_data.report.facilities import gen_index, report_facilities
from watt_data.report.inputs import load_report_data
from watt_data.report.period import monthly_window, weekly_window
from watt_data.report.weather import weather_index

EMPTY = AlertSnapshot("monitoring", "TEST-LOAD", None, "test-rule", ())
EVIDENCE = Path(__file__).resolve().parents[1] / "evidence/results/alerts.json"


def low_eff(folder, kind, start, alerts=EMPTY):
    return build_report_body(kind, start, alerts=alerts, data_dir=folder)["checks"]["low_efficiency"]


def test_no_weather_is_not_applied(report_month_dir):
    got = low_eff(report_month_dir, "monthly", "2024-02-01")  # 전운량 없음
    assert (got["status"], got["facility_days"]) == ("not_applied", None)
    assert got["label"] == "효율 저하일 탐지(원인 미확인): 미적용 · 기상 자료 없음"


def test_first_clear_days_lack_comparison_days(report_month_dir):
    """2024-02-26 주: 02-26~29는 전운량 없음, 03-01~03은 맑은 날이지만 직전 비교일이 7일 미만 → 판정한 날 없음."""
    got = low_eff(report_month_dir, "weekly", "2024-02-26")
    assert got["status"] == "not_applied"
    assert got["label"].endswith("기상 자료 없음·직전 60일 맑은 날 비교일 부족")


def test_judged_month_without_candidates_is_applied_zero(report_month_dir):
    """2024-04: 날마다 맑고 비교일이 충분 → 설비 2기 × 30일 판정, 후보 0건(0건과 미적용을 구분)."""
    got = low_eff(report_month_dir, "monthly", "2024-04-01")
    assert got == {
        "status": "applied",
        "label": "효율 저하일 탐지(원인 미확인): 적용 · 판정 60설비·일",
        "facility_days": 0,
    }


def test_alert_in_period_counts_even_without_judged_days(report_dir):
    """맑은 날이 없는 주라도 받은 스냅샷에 효율 저하일 알림이 있으면 적용으로 보고 알림 날짜를 센다."""
    assert low_eff(report_dir, "weekly", "2024-05-06")["status"] == "not_applied"
    snap = AlertSnapshot(
        "monitoring",
        "L",
        None,
        "r",
        (AlertDay("LOW_EFFICIENCY-BR-PV01-2024-05-10", "LOW_EFFICIENCY", "BR-PV01", date(2024, 5, 10)),),
    )
    got = low_eff(report_dir, "weekly", "2024-05-06", snap)
    assert (got["status"], got["facility_days"]) == ("applied", 1)


def test_history_starts_sixty_days_before(report_month_dir):
    """판정은 기간 첫날의 직전 60일 효율 값을 쓴다(그보다 앞 자료를 더 줘도 결과가 같다)."""
    window = monthly_window(date(2024, 5, 1))
    data = load_report_data(report_month_dir).cut(window.end)
    states = report_facilities(data)
    got = judge_period(gen_index(data), states, window, weather_index(data.weather))
    assert (got.judged, got.candidates) == (31 * 2, 0)
    trimmed = replace(data, generation=tuple(r for r in data.generation if r.day >= window.start - timedelta(days=60)))
    again = judge_period(gen_index(trimmed), states, window, weather_index(trimmed.weather))
    assert (again.judged, again.candidates) == (got.judged, got.candidates)


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음")
def test_real_candidates_equal_alert_days_every_period():
    """실제 제공 데이터: 모든 완결 주·월에서 판정 함수 후보 설비-일 = 근거표 효율 저하일 알림 날짜(같은 규칙)."""
    alerts = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    snap = AlertSnapshot(
        "monitoring",
        "L",
        None,
        "r",
        tuple(
            AlertDay(a["알림ID"], a["유형코드"], a["설비ID"], date.fromisoformat(d))
            for a in alerts
            if a["유형코드"] == "LOW_EFFICIENCY"
            for d in a["해당일자"]
        ),
    )
    full = load_report_data()
    windows = [weekly_window(date(2023, 11, 6) + timedelta(7 * i)) for i in range(147)]
    windows += [
        monthly_window(date(y, m, 1))
        for y in (2023, 2024, 2025, 2026)
        for m in range(1, 13)
        if (2023, 11) <= (y, m) <= (2026, 8)
    ]
    for w in windows:
        data = full.cut(w.end)
        states = report_facilities(data)
        got = judge_period(gen_index(data), states, w, weather_index(data.weather))
        assert got.candidates == low_efficiency_days(snap, [s.facility_id for s in states], w), w
    assert build_report_body("weekly", "2024-03-04", alerts=snap)["checks"]["low_efficiency"]["status"] == "not_applied"
