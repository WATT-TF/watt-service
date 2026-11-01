"""replay/runner.py: 기준일 범위·진행 날짜 목록 (DB 없이 확인하는 부분. 트랜잭션은 data/db/test_replay_db.py)."""

from __future__ import annotations

from datetime import date

import pytest

from watt_data.replay import runner
from watt_data.replay.store import ReplayStateError


class _Span:
    first_day, last_day = date(2023, 11, 1), date(2026, 8, 31)


def test_days_are_half_open():
    assert runner._days(date(2024, 12, 16), date(2024, 12, 18)) == [date(2024, 12, 16), date(2024, 12, 17)]
    assert runner._days(date(2024, 12, 16), date(2024, 12, 16)) == []


@pytest.mark.parametrize("as_of", [date(2023, 11, 1), date(2026, 9, 1)])
def test_range_edges_allowed(as_of):
    runner._check_range(_Span, as_of, "--to")  # 첫날(아무것도 공개 안 함) ~ 마지막 날 + 1(전부 공개)


@pytest.mark.parametrize("as_of", [date(2023, 10, 31), date(2026, 9, 2)])
def test_range_outside_rejected(as_of):
    with pytest.raises(ReplayStateError, match="기준일은 2023-11-01~2026-09-01"):
        runner._check_range(_Span, as_of, "--to")
