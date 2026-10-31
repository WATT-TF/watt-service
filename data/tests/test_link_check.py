"""query/link_check.py: 결과 기반 후속 호출의 연결 검사(DEC-20261031-01 결정 3, 합성 입력)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from watt_data.query import registry
from watt_data.query.common import ToolError, ToolResult
from watt_data.query.judgement import CallRecord
from watt_data.query.link_check import LinkCheck, check_link

IRR, SUN, SMP = "일사합_MJm2", "일조합_hr", "SMP_주간평균_07to18"
# 날짜: (일사, 일조, SMP). 일사 30.25가 두 날(동률), 소수 둘째 자리 값이 있어 반올림하면 날짜 집합이 바뀐다
DAYS = {
    "2024-07-01": ("10.5", "5", "100"),
    "2024-07-02": ("20.37", "6", "180"),
    "2024-07-03": ("30.25", "7", "120"),
    "2024-07-04": ("30.25", "8", "200"),
    "2024-07-05": ("5.1", "3", "150"),
    "2024-07-06": ("15.8", "4", "110"),
}
JUL = {"start_date": "2024-07-01", "end_date": "2024-07-06"}


@pytest.fixture
def frames(make_frames, gen_row, weather_row, smp_row):
    rows = [gen_row("XA-PV01", d, "10") for d in DAYS]
    weather = [weather_row(d, {IRR: irr, SUN: sun}) for d, (irr, sun, _) in DAYS.items()]
    smp = [smp_row(d, {SMP: price}) for d, (_, _, price) in DAYS.items()]
    return make_frames(rows, smp_rows=smp, weather_rows=weather)


def _record(frames, tool, **args) -> CallRecord:
    result = registry.call(tool, args, frames)
    assert isinstance(result, ToolResult), result
    return CallRecord(tool, args, result)


def _rank(frames, order="top", n=3, metric="일사량", period=JUL, **extra) -> CallRecord:
    return _record(frames, "get_daily_ranking", metric=metric, order=order, n=n, **period, **extra)


def _follow(frames, operator, threshold, condition="일사량", period=JUL) -> CallRecord:
    args = {"target_metric": "발전량", "aggregation": "mean", "condition_metric": condition}
    return _record(frames, "get_conditional_summary", **args, operator=operator, threshold=threshold, **period)


def _last(record: CallRecord) -> float:
    return record.result.values[-1].value


@pytest.mark.parametrize(
    ("order", "n", "operator", "expected"),
    [
        ("top", 3, ">=", ("ok", 3, 3)),  # 30.25·30.25·20.37 → >= 20.37 → 3일
        ("bottom", 2, "<=", ("ok", 2, 2)),  # 5.1·10.5 → <= 10.5 → 2일
        ("top", 1, ">=", ("tie", 1, 2)),  # 순위는 07-03 하나, 같은 값 07-04가 순위 밖 → 경계 동률
        ("top", 10, ">=", ("ok", 6, 6)),  # n=10이지만 계산할 수 있는 날은 6일 → 순위 행 수와 비교
    ],
)
def test_threshold_link_compares_matched_with_rank_rows(frames, order, n, operator, expected):
    rank = _rank(frames, order, n)
    check = check_link(rank, _follow(frames, operator, _last(rank)))
    assert (check.kind, check.status, check.rank_rows, check.matched, check.reason) == ("threshold", *expected, None)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"threshold": 20.4}, "threshold"),  # 소수 1자리 반올림 → 07-02가 빠짐
        ({"threshold": 20}, "threshold"),  # 정수 버림
        ({"operator": ">"}, "operator"),  # 값이 같아도 경계 날이 빠짐
        ({"operator": "<="}, "operator"),  # top인데 하위 방향
        ({"condition": "일조시간"}, "metric"),
        ({"period": {"start_date": "2024-07-01", "end_date": "2024-07-05"}}, "period"),
    ],
)
def test_threshold_link_mismatches(frames, change, reason):
    rank = _rank(frames, "top", 3)
    args = {"operator": ">=", "threshold": _last(rank), **change}
    check = check_link(rank, _follow(frames, **args))
    assert (check.kind, check.status, check.reason) == ("threshold", "mismatch", reason)


def test_rank_with_its_own_condition_cannot_be_linked_by_one_threshold(frames):
    rank = _rank(frames, "top", 2, condition_metric="일조시간", operator=">=", threshold=6)
    check = check_link(rank, _follow(frames, ">=", _last(rank)))
    assert (check.status, check.reason) == ("mismatch", "rank_condition")


def test_fewer_matched_days_than_rank_rows_is_a_mismatch(frames):
    rank = _rank(frames, "top", 3)
    follow = _follow(frames, ">=", _last(rank))
    fewer = tuple(replace(c, value=2) if c.key == "matched" else c for c in follow.result.usage.day_counts)
    follow = replace(follow, result=replace(follow.result, usage=replace(follow.result.usage, day_counts=fewer)))
    check = check_link(rank, follow)
    assert (check.status, check.reason, check.matched) == ("mismatch", "fewer_days", 2)


def test_follow_up_without_matched_count_is_a_mismatch(frames):
    rank = _rank(frames, "top", 3)
    follow = _follow(frames, ">=", _last(rank))
    follow = replace(follow, result=replace(follow.result, usage=replace(follow.result.usage, day_counts=())))
    assert check_link(rank, follow).reason == "no_matched"


def test_date_link_accepts_a_rank_date_only(frames):
    rank = _rank(frames, "top", 1, metric="SMP")  # SMP 최고일 07-04
    assert rank.result.values[0].label == "2024-07-04"
    same = _record(frames, "get_settlement", start_date="2024-07-04", end_date="2024-07-04")
    other = _record(frames, "get_settlement", start_date="2024-07-02", end_date="2024-07-02")
    assert check_link(rank, same) == LinkCheck("date", "ok", 1)
    assert (check_link(rank, other).status, check_link(rank, other).reason) == ("mismatch", "date")


def test_a_follow_up_that_is_neither_form_is_not_linked(frames):
    rank = _rank(frames, "top", 1, metric="SMP")
    follow = _record(frames, "get_settlement", **JUL)
    assert check_link(rank, follow) == LinkCheck(None, "mismatch", 1, "not_linked")


def test_empty_rank_result_cannot_be_linked(frames):
    empty = {"start_date": "2024-08-01", "end_date": "2024-08-05"}
    rank = _rank(frames, "top", 3, period=empty)
    assert rank.result.values == ()
    day = _record(frames, "get_settlement", start_date="2024-08-01", end_date="2024-08-01")
    assert check_link(rank, day).reason == "no_rank_rows"
    assert check_link(rank, _follow(frames, ">=", 10.0, period=empty)).reason == "no_rank_rows"


def test_tool_errors_and_non_ranking_first_steps_are_caller_errors(frames):
    rank = _rank(frames, "top", 1)
    follow = _follow(frames, ">=", _last(rank))
    with pytest.raises(ValueError, match="도구 오류"):
        check_link(rank, CallRecord("get_settlement", {}, ToolError("bad_date", "날짜")))
    with pytest.raises(ValueError, match="1단계"):
        check_link(_record(frames, "get_smp", kind="주간평균", **JUL), follow)


def test_link_check_requires_a_reason_only_for_mismatch():
    with pytest.raises(ValueError):
        LinkCheck("date", "ok", 1, "date")
    with pytest.raises(ValueError):
        LinkCheck("date", "mismatch", 1)
