"""연결 검사(DEC-20261031-01 결정 3) — 제공 원본으로 실행. 공개 문항의 기간·지표 조합은 쓰지 않는다(변형 기간).

조건 만족 일수는 도구 대신 02 원본 행에서 따로 센 값과도 맞춘다.
"""

from __future__ import annotations

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import registry
from watt_data.query.judgement import CallRecord
from watt_data.query.link_check import LinkCheck, check_link

pytestmark = [
    pytest.mark.needs_data,
    pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)"),
]

Y2025 = {"start_date": "2025-01-01", "end_date": "2025-12-31"}
COLUMNS = {"일사량": "일사합_MJm2", "일조시간": "일조합_hr"}


@pytest.fixture(scope="module")
def frames():
    from watt_data.query.frames import load_frames

    return load_frames()


def _record(frames, tool, args) -> CallRecord:
    return CallRecord(tool, args, registry.call(tool, args, frames))


def _pair(frames, metric, order, n, period, threshold=None):
    rank = _record(frames, "get_daily_ranking", {"metric": metric, "order": order, "n": n, **period})
    value = rank.result.values[-1].value if threshold is None else threshold
    follow_args = {"target_metric": "이용률", "aggregation": "mean", "condition_metric": metric}
    follow_args |= {"operator": ">=" if order == "top" else "<=", "threshold": value, **period}
    return rank, _record(frames, "get_conditional_summary", follow_args)


def _raw_count(frames, metric, operator, threshold, period):
    column, lo, hi = COLUMNS[metric], period["start_date"], period["end_date"]
    values = [float(r[column]) for r in frames.weather if lo <= r["일자"] <= hi and r[column].strip()]
    return sum(1 for v in values if (v >= threshold if operator == ">=" else v <= threshold))


@pytest.mark.parametrize(
    ("metric", "order", "n", "period", "expected"),
    [
        ("일사량", "top", 5, Y2025, "ok"),
        ("일사량", "bottom", 5, Y2025, "ok"),
        ("일조시간", "top", 5, Y2025, "tie"),  # 5위 값과 같은 날이 순위 밖에 하나 더 있다
        # 일사 제공이 03-07부터라 n=10인데 순위는 4행 → n이 아니라 순위 행 수와 비교
        ("일사량", "top", 10, {"start_date": "2024-03-01", "end_date": "2024-03-10"}, "ok"),
    ],
)
def test_threshold_link_on_provided_data(frames, metric, order, n, period, expected):
    rank, follow = _pair(frames, metric, order, n, period)
    check = check_link(rank, follow)
    operator = follow.args["operator"]
    assert check.matched == _raw_count(frames, metric, operator, follow.args["threshold"], period)
    assert (check.kind, check.status) == ("threshold", expected)
    assert check.rank_rows == len(rank.result.values) <= n


def test_rounded_threshold_is_caught(frames):
    rank, _ = _pair(frames, "일사량", "top", 5, Y2025)
    rounded = round(rank.result.values[-1].value, 1)
    assert rounded != rank.result.values[-1].value  # 원본 값은 소수 둘째 자리까지 있다
    _, follow = _pair(frames, "일사량", "top", 5, Y2025, threshold=rounded)
    assert (check_link(rank, follow).status, check_link(rank, follow).reason) == ("mismatch", "threshold")


def test_date_link_from_the_smp_top_day(frames):
    rank = _record(frames, "get_daily_ranking", {"metric": "SMP", "order": "top", "n": 1, **Y2025})
    day = rank.result.values[0].label
    follow = _record(frames, "get_settlement", {"start_date": day, "end_date": day})
    assert check_link(rank, follow) == LinkCheck("date", "ok", 1)
