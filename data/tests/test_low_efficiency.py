"""evidence/low_efficiency.py: 효율 저하일 판정 조건 (합성 입력 + 실제 데이터 회귀, DEC-20261031-02)."""

from __future__ import annotations

import csv
import json
from datetime import date, timedelta
from decimal import Decimal

import pytest

from watt_data.evidence import low_efficiency as le
from watt_data.evidence import low_efficiency_alert as lea
from watt_data.paths import find_data_dir, provided_files
from watt_data.replay.tables import MAPPING

D0 = date(2024, 9, 1)
CLEAR = le.Weather(Decimal("1.5"), Decimal(0), Decimal(20))
FULL = le.GenDay(Decimal(1000), Decimal(100))  # 효율 = 1000 ÷ (100 × 20) = 0.5


def gen(kwh="1000", cap="100"):
    return le.gen_from_row(kwh, cap)


def history(n, value="0.5", end=D0, zeros=0):
    """`end` 전날부터 거꾸로 n일, 그중 처음 `zeros`일은 효율 0."""
    out = {}
    for i in range(1, n + 1):
        out[end - timedelta(days=i)] = Decimal(0) if i <= zeros else Decimal(value)
    return out


def judge(g=FULL, w=CLEAR, h=None, day=D0):
    return le.judge_day("XA-PV01", day, g, w, history(10) if h is None else h)


# ---------- 맑음·자료 조건 ----------


def test_clear_day_is_cloud_two_or_less_and_no_rain():
    assert judge(w=le.Weather(Decimal(2), Decimal(0), Decimal(20))).status != le.NOT_JUDGED
    assert judge(w=le.Weather(Decimal("2.1"), Decimal(0), Decimal(20))).reason == le.NOT_CLEAR_DAY
    assert judge(w=le.Weather(Decimal(0), Decimal("0.1"), Decimal(20))).reason == le.NOT_CLEAR_DAY


@pytest.mark.parametrize(
    ("weather", "reason"),
    [
        (None, le.NO_WEATHER),
        (le.Weather(None, Decimal(0), Decimal(20)), le.NO_WEATHER),
        (le.Weather(Decimal(1), None, Decimal(20)), le.NO_WEATHER),
        (le.Weather(Decimal(1), Decimal(0), None), le.NO_IRRADIANCE),
        (le.Weather(Decimal(1), Decimal(0), Decimal(0)), le.NO_IRRADIANCE),
    ],
)
def test_missing_weather_or_irradiance_is_not_judged(weather, reason):
    j = judge(w=weather)
    assert (j.status, j.reason, j.ratio) == (le.NOT_JUDGED, reason, None)


@pytest.mark.parametrize(
    ("g", "reason"),
    [
        (gen(cap=""), le.NO_CAPACITY),
        (gen(cap="0"), le.NO_CAPACITY),
        (gen(kwh="0"), le.ZERO_GENERATION),  # 기존 ZERO_GEN 알림이 맡는다
        (gen(kwh=""), le.GENERATION_MISSING),
    ],
)
def test_target_row_problems_are_not_judged(g, reason):
    assert (judge(g=g).status, judge(g=g).reason) == (le.NOT_JUDGED, reason)


def test_weather_columns_come_from_mapping():
    spec = next(s for s in json.loads(MAPPING.read_text(encoding="utf-8")) if s["table"] == "provided.weather_daily")
    assert set(le.WEATHER_COLUMNS) <= set(spec["columns"])


# ---------- 비교일·기준값 ----------


def test_ratio_at_limit_is_candidate_and_just_above_is_not():
    at = judge(g=gen(kwh="600"))  # 0.3 ÷ 0.5 = 0.6
    assert (at.status, at.ratio) == (le.CANDIDATE, Decimal("0.6"))
    above = judge(g=gen(kwh="601"))
    assert above.status == le.NOT_CANDIDATE and above.ratio > le.RATIO_LIMIT


def test_needs_seven_comparison_days():
    six = judge(g=gen(kwh="100"), h=history(6))
    assert (six.status, six.reason, six.comparison_days) == (le.NOT_JUDGED, le.FEW_COMPARISON_DAYS, 6)
    seven = judge(g=gen(kwh="100"), h=history(7))
    assert (seven.status, seven.comparison_days) == (le.CANDIDATE, 7)


def test_window_is_d60_to_d1_and_ignores_target_and_future_days():
    h = history(7)
    h[D0 - timedelta(days=60)] = Decimal("0.5")  # 포함
    h[D0 - timedelta(days=61)] = Decimal("9")  # 제외
    h[D0] = Decimal("9")  # 대상일 제외
    h[D0 + timedelta(days=1)] = Decimal("9")  # 미래 제외
    j = judge(h=h)
    assert j.comparison_days == 8
    assert (j.comparison_start, j.comparison_end) == (D0 - timedelta(days=60), D0 - timedelta(days=1))
    assert j.baseline == Decimal("0.5")


def test_zero_days_stay_in_comparison_and_nonpositive_baseline_is_not_judged():
    j = judge(g=gen(kwh="100"), h=history(11, zeros=1))
    assert (j.comparison_days, j.comparison_zero_days, j.baseline) == (11, 1, Decimal("0.5"))
    half = judge(h=history(8, zeros=4))  # 중앙값 = (0 + 0.5) ÷ 2 > 0
    assert half.baseline == Decimal("0.25")
    most = judge(h=history(8, zeros=5))
    assert (most.status, most.reason, most.baseline) == (le.NOT_JUDGED, le.BASELINE_NONPOSITIVE, Decimal(0))


def test_step_keeps_clear_zero_days_and_drops_old_days():
    h: dict[date, Decimal] = {D0 - timedelta(days=70): Decimal(1)}
    le.step("XA-PV01", D0, gen(kwh="0"), CLEAR, h)  # 판정은 안 하지만 비교일로는 남는다
    assert h == {D0: Decimal(0)}
    le.step("XA-PV01", D0 + timedelta(days=1), FULL, le.Weather(Decimal(5), Decimal(0), Decimal(20)), h)
    assert h == {D0: Decimal(0)}  # 흐린 날은 비교일이 아니다


def test_judge_all_matches_step_by_step():
    days = [D0 + timedelta(days=i) for i in range(20)]
    g = {("XA-PV01", d): gen(kwh=str(1000 - 40 * i)) for i, d in enumerate(days)}
    w = {d: CLEAR for d in days}
    h: dict[date, Decimal] = {}
    assert le.judge_all(g, w) == [le.step("XA-PV01", d, g[("XA-PV01", d)], CLEAR, h) for d in days]


# ---------- 단위 보정 caveat (실제 사용한 비교일 기준) ----------


def test_unit_caveat_when_target_in_first_half_2025():
    j = judge(day=date(2025, 3, 9), h=history(7, end=date(2025, 3, 9)))
    assert j.unit_corrected


def test_unit_caveat_when_only_used_comparison_day_is_june():
    day = date(2025, 7, 20)
    h = {date(2025, 6, 30): Decimal("0.5"), **{date(2025, 7, i): Decimal("0.5") for i in range(10, 16)}}
    assert judge(day=day, h=h).unit_corrected


def test_no_unit_caveat_when_window_covers_june_but_no_day_used():
    day = date(2025, 8, 23)  # 비교 기간 06-24~08-22, 실제 비교일은 07-07부터
    h = {date(2025, 7, i): Decimal("0.5") for i in range(7, 20)}
    j = judge(day=day, h=h)
    assert j.comparison_start == date(2025, 7, 7) and not j.unit_corrected


# ---------- 묶음·문장 ----------


def cand(day, ratio, unit=False, n=10):
    eff = Decimal(ratio) * Decimal("0.5")
    return le.DayJudgement(
        "XA-PV01", day, le.CANDIDATE, None, eff, Decimal("0.5"), Decimal(ratio), n, 0,
        day - timedelta(days=30), day - timedelta(days=1), unit, CLEAR,
    )  # fmt: skip


def test_fold_keeps_lowest_ratio_and_earliest_on_tie():
    detail = lea.fold(None, cand(D0, "0.5"), ["XB-PV01"], [{"alert_id": "ZERO_GEN-XA-PV01-2024-08-30"}])
    detail = lea.fold(detail, cand(D0 + timedelta(days=1), "0.4", unit=True), ["XC-PV01"], [{"alert_id": "ignored"}])
    detail = lea.fold(detail, cand(D0 + timedelta(days=2), "0.4"), [])
    assert (detail["representative_ratio"], detail["representative_date"]) == (0.4, "2024-09-02")
    assert detail["same_day_facilities"] == ["XB-PV01", "XC-PV01"]
    assert detail["prior_alerts"] == [{"alert_id": "ZERO_GEN-XA-PV01-2024-08-30"}]
    assert detail["data_caveats"] == [le.UNIT_CAVEAT]
    assert [d["date"] for d in detail["daily"]] == ["2024-09-01", "2024-09-02", "2024-09-03"]
    assert detail["rule_version"] == "v1"


def test_prior_alerts_are_same_facility_missing_or_zero_ending_within_three_days():
    a = [
        lea.PriorAlert("MISSING_ROW-XA-PV01-2024-08-28", "MISSING_ROW", "XA-PV01", date(2024, 8, 28), date(2024, 8, 29)),
        lea.PriorAlert("ZERO_GEN-XA-PV01-2024-08-31", "ZERO_GEN", "XA-PV01", date(2024, 8, 31), date(2024, 8, 31)),
        lea.PriorAlert("ZERO_GEN-XA-PV01-2024-08-27", "ZERO_GEN", "XA-PV01", date(2024, 8, 27), date(2024, 8, 28)),  # D-4에 끝남
        lea.PriorAlert("ZERO_GEN-XB-PV01-2024-08-31", "ZERO_GEN", "XB-PV01", date(2024, 8, 31), date(2024, 8, 31)),
        lea.PriorAlert("UNIT_CORRECTED-XA-PV01-2024-08-31", "UNIT_CORRECTED", "XA-PV01", date(2024, 8, 31), date(2024, 8, 31)),
    ]  # fmt: skip
    assert [x["alert_id"] for x in lea.prior_alerts("XA-PV01", D0, a)] == [
        "MISSING_ROW-XA-PV01-2024-08-28",  # D-3에 끝남(포함)
        "ZERO_GEN-XA-PV01-2024-08-31",
    ]


def test_sentences_follow_decision_and_avoid_cause_words():
    one = lea.fold(
        None, cand(D0, "0.522"), ["XB-PV01"], [{"alert_id": "Z-1", "start": "2024-08-31", "end": "2024-08-31"}]
    )
    fact = lea.observed_fact("가나 태양광(XA-PV01)", one)
    assert (
        fact
        == "가나 태양광(XA-PV01)의 2024-09-01 일사량 대비 효율(kWh/kW/MJ)이 직전 60일 맑은 날 10일 중앙값의 52.2%였습니다."
    )
    text = lea.comparison_text(one, {"XB-PV01": "마바 태양광(XB-PV01)"})
    assert "같은 날 마바 태양광(XB-PV01)도 이 기준에 해당했습니다. 모두 원인은 확인하지 않았습니다." in text
    assert "직전에 기록된 알림: Z-1(2024-08-31)." in text
    two = lea.fold(one, cand(D0 + timedelta(days=1), "0.5"), [])
    assert lea.observed_fact("가나 태양광(XA-PV01)", two).endswith("가장 낮은 날은 2024-09-02(50.0%)입니다.")
    for sentence in (fact, text, lea.NEXT_ACTION, *lea.LIMITATIONS):
        assert not any(word in sentence for word in ("때문", "뒤라서", "고장 탐지", "이상 원인"))


# ---------- 실제 데이터 회귀 (DEC-20261031-02 실험 결과) ----------


def _real():
    files = provided_files()
    with files["02"].open(encoding="utf-8-sig", newline="") as f:
        weather = {date.fromisoformat(r["일자"]): le.weather_from_row(r) for r in csv.DictReader(f)}
    with files["01"].open(encoding="utf-8-sig", newline="") as f:
        g = {(r["설비ID"], date.fromisoformat(r["일자"])): le.gen_from_row(r["발전량_kWh"], r["설비용량_kW"]) for r in csv.DictReader(f)}  # fmt: skip
    return le.judge_all(g, weather)


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_real_data_matches_decision_experiment():
    js = _real()
    reasons = {r: sum(j.reason == r for j in js) for r in le.REASONS}
    assert len(js) == 6506
    assert reasons == {
        le.NO_WEATHER: 1764, le.NOT_CLEAR_DAY: 3746, le.NO_IRRADIANCE: 132, le.NO_CAPACITY: 0,
        le.ZERO_GENERATION: 2, le.GENERATION_MISSING: 0, le.FEW_COMPARISON_DAYS: 102, le.BASELINE_NONPOSITIVE: 0,
    }  # fmt: skip
    assert sum(j.status == le.NOT_CANDIDATE for j in js) == 749
    got = {(j.facility_id, j.day.isoformat()): (lea.percent(j.ratio), j.comparison_days) for j in js if j.is_candidate}
    assert got == {
        ("BR-PV05", "2024-08-09"): ("53.7", 7), ("BR-PV05", "2024-10-12"): ("54.1", 12),
        ("SB-PV01", "2024-11-11"): ("1.6", 12), ("SB-PV02", "2024-11-11"): ("2.6", 12),
        ("BR-PV05", "2024-12-02"): ("10.6", 16), ("BR-PV05", "2025-03-09"): ("49.8", 14),
        ("BR-PV03", "2025-04-18"): ("49.7", 20), ("BR-PV05", "2025-08-23"): ("53.2", 10),
        ("BR-PV05", "2025-08-24"): ("52.2", 11), ("BR-PV05", "2025-12-09"): ("14.0", 17),
        ("BR-PV05", "2025-12-22"): ("21.8", 18),
    }  # fmt: skip
    unit = {(j.facility_id, j.day.isoformat()) for j in js if j.is_candidate and j.unit_corrected}
    assert unit == {("BR-PV05", "2025-03-09"), ("BR-PV03", "2025-04-18")}
    judged = [j for j in js if j.status != le.NOT_JUDGED]
    assert sum(j.unit_corrected and not le.in_unit_period(j.day) for j in judged) == 60  # 경계: 비교일만 상반기
    assert (min(j.day for j in judged), max(j.day for j in judged)) == (date(2024, 3, 21), date(2025, 12, 30))
