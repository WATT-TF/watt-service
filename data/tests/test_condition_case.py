"""조건 호출 판정 v0.5(조건부 근거 합의 2절): 대상 쪽 먼저(A행), 그다음 조건 쪽 B1~B7, `outside_span`.

합성 데이터만 쓴다(공개 질문 원문·ID·정답값 없음). 설비는 conftest의 XA-PV01·XA-PV02·XB-PV01이다.
합성 일사는 07-03~07-08에만 값이 있고(제공 기간), 07-06은 기간 중간 결측, 07-01·02와 07-09·10은 제공 기간 밖이다.
"""

from __future__ import annotations

import pytest

from watt_data.query import registry
from watt_data.query.common import ToolResult
from watt_data.query.condition_case import condition_case
from watt_data.query.judgement import CallRecord, judge

IRR = "일사합_MJm2"
BOTH = ["XA-PV01", "XB-PV01"]
SUNNY = {"condition_metric": "일사량", "operator": ">=", "threshold": 0}
NEVER = {**SUNNY, "threshold": 1000}


@pytest.fixture
def frames(make_frames, gen_row, weather_row):
    days = [f"2024-07-{d:02d}" for d in range(1, 11)]
    gen = [gen_row(f, day, "5") for f in BOTH for day in days if not (f == "XB-PV01" and day == "2024-07-04")]
    gen += [gen_row(f, day, "1") for f in BOTH for day in ("2023-11-01", "2026-08-31")]  # 짧은 이력 설비가 아니게
    gen += [gen_row("XA-PV02", "2025-01-01", "3")]  # 2025년부터 데이터가 있는 설비(요청 기간에는 없음)
    irradiance = {
        day: ("" if day in ("2024-07-01", "2024-07-02", "2024-07-06", "2024-07-09", "2024-07-10") else "12")
        for day in days
    }
    weather = [weather_row(day, {IRR: value}) for day, value in irradiance.items()]
    return make_frames(gen, weather_rows=weather)


def _run(frames, start, end, condition=SUNNY, facility_ids=BOTH, tool="get_conditional_summary"):
    if tool == "get_conditional_summary":
        args = {"target_metric": "발전량", "aggregation": "sum"}
    else:
        args = {"metric": "발전량"}
    args = {**args, "start_date": start, "end_date": end, "facility_ids": facility_ids, **condition}
    result = registry.call(tool, args, frames)
    assert isinstance(result, ToolResult), result
    judged = judge([CallRecord(tool, args, result)], frames)
    counts = {k: c["value"] for k, c in result.usage.to_dict()["day_counts"].items()}
    return result, judged, counts, condition_case(args, result, frames, _window(result))


def _window(result):
    from watt_data.query.selection import Period

    return Period(result.usage.start, result.usage.end) if result.usage.start else None


@pytest.mark.parametrize(
    ("start", "end", "condition", "case", "status", "reasons", "counts"),
    [
        # 정상 집계
        ("2024-07-03", "2024-07-05", SUNNY, "B1", "answered", (), (3, 3, 0, 0)),
        # 정상 집계 + 기간 중간 결측(07-06)
        ("2024-07-05", "2024-07-07", SUNNY, "B7", "answered", (), (2, 2, 1, 0)),
        # 정상 집계 + 조건 지표 제공 기간 밖 일부(07-01·02): 사유가 아니다
        ("2024-07-01", "2024-07-04", SUNNY, "B2", "answered", (), (2, 2, 2, 2)),
        # 확인한 날 중 만족한 날 없음: answered(주최 측 회신 2-①)
        ("2024-07-03", "2024-07-05", NEVER, "B3", "answered", (), (3, 0, 0, 0)),
        # 조건 전체가 제공 기간 밖: 값이 없어도 partial
        ("2024-07-01", "2024-07-02", SUNNY, "B5", "partial", ("condition_not_available",), (0, 0, 2, 2)),
        # 조건 전체 판단 불가, 기간 규칙 아님(기간 중간 결측 하루만): refused 유지[팀 정책]
        ("2024-07-06", "2024-07-06", SUNNY, "B6", "refused", ("no_valid_values",), (0, 0, 1, 0)),
    ],
)
def test_condition_rows(frames, start, end, condition, case, status, reasons, counts):
    result, judged, found, picked = _run(frames, start, end, condition)
    assert picked == case
    assert (judged.status, judged.calls[0].reasons) == (status, reasons)
    assert (found["judged"], found["matched"], found["unknown"], found["outside_span"]) == counts
    assert found["outside_span"] <= found["unknown"]


def test_matched_day_without_target_rows_stays_refused(frames):
    # B4: 07-04는 조건을 만족하지만 XB-PV01 행이 없다 → 계산할 날이 없음
    result, judged, found, picked = _run(frames, "2024-07-04", "2024-07-04", facility_ids=["XB-PV01"])
    assert (picked, found["matched"], found["candidate"]) == ("B4", 1, 0)
    assert judged.status == "refused" and "ZERO_OR_MISSING_DAYS" in judged.caveats


def test_named_facility_without_data_is_refused_even_with_no_matched_day(frames):
    # A2: 지명 설비가 요청 기간에 데이터가 없으면 대상 쪽 범위가 없다 → 만족 0일이어도 answered로 바꾸지 않는다
    result, judged, found, picked = _run(frames, "2024-07-03", "2024-07-05", NEVER, facility_ids=["XA-PV02"])
    assert picked is None and found["judged"] == 3 and found["matched"] == 0
    assert judged.status == "refused" and "named_facility_no_data" in judged.calls[0].reasons


def test_target_side_problem_with_no_matched_day_is_partial(frames):
    # A5 + B3: 데이터가 있는 설비는 만족 0일(answered), 지명 설비 하나는 데이터 없음 → partial
    result, judged, found, picked = _run(frames, "2024-07-03", "2024-07-05", NEVER, facility_ids=["XA-PV01", "XA-PV02"])
    assert picked == "B3"
    assert (judged.status, judged.calls[0].reasons) == ("partial", ("named_facility_no_data",))


def test_period_partly_outside_support_keeps_its_reason_with_the_condition_row(frames):
    # A5 + B5: 기간 일부가 지원 범위 밖(대상 쪽 사유)이고, 잘린 하루는 일사 제공 기간 밖(조건 쪽) → 두 사유 모두 남는다
    result, judged, found, picked = _run(frames, "2023-10-31", "2023-11-01", facility_ids=["XA-PV01"])
    assert (picked, found["judged"], found["outside_span"]) == ("B5", 0, 1)
    assert (judged.status, judged.calls[0].reasons) == ("partial", ("period_clipped", "condition_not_available"))
    assert "OUT_OF_SCOPE" in judged.caveats


def test_ranking_with_condition_follows_the_same_table(frames):
    _, no_match, _, picked = _run(frames, "2024-07-03", "2024-07-05", NEVER, tool="get_daily_ranking")
    assert (picked, no_match.status) == ("B3", "answered")
    _, outside, _, picked = _run(frames, "2024-07-01", "2024-07-02", tool="get_daily_ranking")
    assert (picked, outside.status, outside.calls[0].reasons) == ("B5", "partial", ("condition_not_available",))


def test_unconditioned_calls_are_not_affected(frames):
    args = {"metric": "발전량", "start_date": "2024-07-01", "end_date": "2024-07-05", "facility_ids": BOTH}
    result = registry.call("get_daily_ranking", args, frames)
    assert condition_case(args, result, frames, _window(result)) is None
