"""조건 호출 판정 v0.5 — 조건부 근거 합의 2절 테스트 사례 1~14(제공 원본으로 실행).

번호는 합의 문서 2절 표의 번호다. 대상 쪽(A행)을 먼저 보고 조건 쪽(B행)은 `usage.day_counts`로 나눈다.
"""

from __future__ import annotations

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import registry
from watt_data.query.common import ToolResult
from watt_data.query.judgement import CallRecord, judge

pytestmark = [
    pytest.mark.needs_data,
    pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)"),
]

SIX = ["BR-PV01", "BR-PV03", "BR-PV04", "BR-PV05", "SB-PV01", "SB-PV02"]
IRR, SUN, TEMP, RAIN = "일사량", "일조시간", "평균기온", "강수량"
PERIOD_CODES = {"NO_IRRADIANCE_BEFORE_2024_03", "NO_WEATHER_2026"}


@pytest.fixture(scope="module")
def frames():
    from watt_data.query.frames import load_frames

    return load_frames()


def _run(frames, start, end, metric, op, threshold, facility_ids=SIX, target="발전량", how="mean"):
    args = {"target_metric": target, "aggregation": how, "start_date": start, "end_date": end}
    args |= {"condition_metric": metric, "operator": op, "threshold": threshold}
    if facility_ids is not None:
        args["facility_ids"] = facility_ids
    result = registry.call("get_conditional_summary", args, frames)
    assert isinstance(result, ToolResult), result
    judged = judge([CallRecord("get_conditional_summary", args, result)], frames)
    counts = {k: c["value"] for k, c in result.usage.to_dict()["day_counts"].items()}
    return judged, counts


@pytest.mark.parametrize(
    ("case", "call", "counts", "status", "caveats"),
    [
        (1, ("2025-02-20", "2025-02-28", IRR, ">=", 29), (7, 0, 2, 0), "answered", ()),
        (2, ("2024-02-28", "2024-03-06", SUN, ">=", 12), (1, 0, 7, 0), "answered", ()),
        (3, ("2024-02-15", "2024-03-15", IRR, ">=", 25), (9, 0, 21, 21), "answered", ("NO_IRRADIANCE_BEFORE_2024_03",)),
        (4, ("2026-01-01", "2026-01-31", TEMP, ">=", 0), (0, 0, 31, 31), "partial", ("NO_WEATHER_2026",)),
        (12, ("2025-02-23", "2025-02-23", IRR, ">=", 10), (0, 0, 1, 0), "refused", ()),
    ],
)
def test_cases_without_presented_values(frames, case, call, counts, status, caveats):
    """값을 내지 않는 경우: 만족 0일(B3)·조건 전체 기간 규칙 결측(B5)·조건 전체 판단 불가(B6)."""
    judged, found = _run(frames, *call)
    assert (found["judged"], found["matched"], found["unknown"], found["outside_span"]) == counts, case
    assert (judged.status, judged.caveats) == (status, caveats), case
    if case == 4:
        assert judged.calls[0].reasons == ("condition_not_available",)
    if case == 12:  # 요청 기간이 아니라 지원 기간 기준 제공 기간이라 부분관측일 하루는 기간 규칙 결측이 아니다
        assert judged.calls[0].reasons == ("no_valid_values",)


@pytest.mark.parametrize(
    ("case", "call", "counts", "outside_codes"),
    [
        (9, ("2024-02-15", "2024-03-15", IRR, ">=", 10), (9, 7, 21, 21), {"NO_IRRADIANCE_BEFORE_2024_03"}),
        (11, ("2024-02-15", "2024-11-30", IRR, ">=", 10), (268, 206, 22, 21), {"NO_IRRADIANCE_BEFORE_2024_03"}),
        (13, ("2025-02-23", "2025-02-28", IRR, ">=", 10), (4, 3, 2, 0), set()),
        (14, ("2024-11-01", "2024-11-19", IRR, ">=", 10), (18, 13, 1, 0), set()),
    ],
)
def test_cases_with_values_are_answered(frames, case, call, counts, outside_codes):
    """정상 집계 + 조건 기간 규칙 결측 일부(B2) 또는 기간 중간 결측만(B7): answered, 사유 없음."""
    judged, found = _run(frames, *call)
    assert (found["judged"], found["matched"], found["unknown"], found["outside_span"]) == counts, case
    assert found["candidate"] > 0
    assert (judged.status, judged.calls[0].reasons) == ("answered", ()), case
    assert set(judged.caveats) & PERIOD_CODES == outside_codes, case


def test_case_11_unknown_mixes_period_rule_and_mid_period_days(frames):
    # 결측 22일 = 일사 제공 시작 전 21일 + 기간 중간 1일. outside_span만 기간 규칙 쪽이다
    judged, found = _run(frames, "2024-02-15", "2024-11-30", IRR, ">=", 10)
    assert found["unknown"] - found["outside_span"] == 1
    assert "ZERO_OR_MISSING_DAYS" in judged.caveats


def test_case_5_target_metric_outside_its_span_stays_refused(frames):
    # A3: 대상 지표(일사)가 요청 기간 전체에서 제공 기간 밖 → 조건 지표 예외가 대상 지표로 번지지 않는다
    judged, found = _run(frames, "2023-12-01", "2023-12-31", RAIN, ">=", 1, facility_ids=None, target=IRR, how="sum")
    assert (found["judged"], found["matched"], found["candidate"]) == (31, 11, 0)
    assert judged.status == "refused" and "metric_not_available" in judged.calls[0].reasons
    assert judged.caveats == ("NO_IRRADIANCE_BEFORE_2024_03",)


def test_case_6_named_facility_without_data_stays_refused(frames):
    # A2: 만족 0일 규칙이 대상 쪽 거부로 번지지 않는다
    judged, found = _run(frames, "2025-01-01", "2025-12-31", TEMP, ">=", 50, facility_ids=["BR-PV06"])
    assert (found["judged"], found["matched"]) == (365, 0)
    assert (judged.status, judged.caveats) == ("refused", ("SHORT_HISTORY_FACILITY",))


def test_case_7_mixed_named_facilities_with_no_matched_day_is_partial(frames):
    # A5 + B3
    judged, found = _run(frames, "2025-01-01", "2025-12-31", TEMP, ">=", 50, facility_ids=["BR-PV06", "BR-PV03"])
    assert (found["judged"], found["matched"]) == (365, 0)
    assert (judged.status, judged.caveats) == ("partial", ("SHORT_HISTORY_FACILITY",))
    assert judged.calls[0].reasons == ("named_facility_no_data",)


def test_case_8_clipped_period_with_no_matched_day_is_partial(frames):
    # A5 + B3: 기간 일부가 지원 범위 밖
    judged, found = _run(frames, "2023-10-01", "2023-11-30", TEMP, ">=", 50, facility_ids=["BR-PV03"])
    assert (found["judged"], found["matched"], found["unknown"]) == (30, 0, 0)
    assert (judged.status, judged.caveats, judged.calls[0].reasons) == (
        "partial",
        ("OUT_OF_SCOPE",),
        ("period_clipped",),
    )


def test_case_10_matched_days_without_target_rows_stay_refused(frames):
    # B4
    judged, found = _run(frames, "2024-12-12", "2024-12-17", TEMP, ">=", -50, facility_ids=["SB-PV01"])
    assert (found["judged"], found["matched"], found["candidate"]) == (6, 6, 0)
    assert (judged.status, judged.caveats) == ("refused", ("ZERO_OR_MISSING_DAYS",))


def test_conditional_ranking_with_no_matched_day_is_answered(frames):
    args = {"metric": "발전량", "facility_ids": SIX, "start_date": "2024-12-01", "end_date": "2024-12-31", "n": 3}
    args |= {"condition_metric": TEMP, "operator": ">=", "threshold": 20}
    result = registry.call("get_daily_ranking", args, frames)
    counts = {k: c["value"] for k, c in result.usage.to_dict()["day_counts"].items()}
    assert (counts["judged"], counts["matched"]) == (31, 0) and result.values == ()
    assert judge([CallRecord("get_daily_ranking", args, result)], frames).status == "answered"
