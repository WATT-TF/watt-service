"""리플레이 알림 상세 비교(`repository.get_replay_alert_comparisons`, P3-D08) — DB 없이 합성 자료·가짜 연결로 확인한다.

실제 PG16 리플레이(공개 뷰 = 제공 CSV, 세대·상한이 v_clock과 같음)는 data/db/test_replay_compare_db.py(replay_pg16_check.sh).
"""

from __future__ import annotations

import re
from datetime import date

import pytest

from watt_data.db import replay_compare, repository
from watt_data.db.replay_compare import COMPARE_META, MASTER_FILE, SQL, comparisons_from
from watt_data.evidence.alert_compare import InputMismatchError, facility_from, period_from, segment_stats
from watt_data.evidence.alert_query import AlertNotFoundError
from watt_data.evidence.provided import index_master, iter_days

D = date.fromisoformat
AID = "MISSING_ROW-F1-2024-12-12"
MASTER_ROWS = [
    {"설비ID": "F1", "기간시작": "2024-01-01", "기간종료": "2026-12-31"},
    {"설비ID": "F2", "기간시작": "2024-01-01", "기간종료": "2024-12-31"},
    {"설비ID": "F3", "기간시작": "2025-06-01", "기간종료": "2026-12-31"},  # 2025-06 에 들어오는 설비
]
MASTER = index_master(MASTER_ROWS)


def row(kwh, cap="100", unit="N"):
    return {"발전량_kWh": kwh, "설비용량_kW": cap, "단위보정": unit}


def alert(end="2024-12-16", affected=None):
    return {
        "알림ID": AID,
        "유형코드": "MISSING_ROW",
        "유형": "발전량 행 없음",
        "구분": "주의",
        "설비ID": "F1",
        "설비명": "설비1",
        "시작": "2024-12-12",
        "종료": end,
        "해당일자": affected or list(iter_days("2024-12-12", end)),
    }


def f01_until(public_until, f1_missing=("2024-12-12", "2024-12-16")):
    """F1: 12-12~12-16 행 없음, 나머지 10. F2: 매일 5(12-13만 0). F3: 기간 시작부터 7. 모두 공개 상한까지만."""
    out = {}
    for d in iter_days("2024-11-01", public_until):
        if not f1_missing[0] <= d <= f1_missing[1]:
            out[("F1", d)] = row("10")
        if d <= "2024-12-31":
            out[("F2", d)] = row("0" if d == "2024-12-13" else "5")
        if d >= "2025-06-01":
            out[("F3", d)] = row("7")
    return out


def dates_in(value):
    """응답 안의 모든 YYYY-MM-DD 문자열."""
    if isinstance(value, dict):
        return [d for v in value.values() for d in dates_in(v)]
    if isinstance(value, list):
        return [d for v in value for d in dates_in(v)]
    return [value] if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else []


def after(got):
    return next(s for s in got["before_after"]["segments"] if s["name"] == "after")


# --- (다) 진행 중 알림: 이후 구간 0일 -------------------------------------------------------------


def test_ongoing_alert_after_segment_is_empty_and_marked_unpublished():
    pu = "2024-12-16"  # 알림 끝날 = 공개 상한
    got = comparisons_from(alert(), MASTER, f01_until(pu), pu)
    seg = after(got)
    assert seg["unpublished_days"] == 7
    assert (seg["start"], seg["end"], seg["calendar_days"], seg["days"]) == (None, None, 0, [])
    assert (seg["sum_kwh"], seg["sum_complete"]) == (None, False)
    assert seg["not_comparable_reason"] == "기준일 뒤 7일은 아직 공개되지 않음"
    assert "행 없음" not in seg["status_counts"]  # 공개 전 날을 빠진 날로 세지 않는다


def test_after_segment_partly_published_counts_only_published_days():
    pu = "2024-12-19"  # 끝난 알림(12-16) 뒤 3일만 공개
    got = comparisons_from(alert(), MASTER, f01_until(pu), pu)
    seg = after(got)
    assert (seg["start"], seg["end"], seg["calendar_days"], seg["unpublished_days"]) == (
        "2024-12-17",
        "2024-12-19",
        3,
        4,
    )
    assert (seg["sum_kwh"], seg["valid_days"], seg["expected_days"], seg["sum_complete"]) == (30, 3, 3, False)
    assert seg["not_comparable_reason"] == "기준일 뒤 4일은 아직 공개되지 않음(공개된 3일만 집계)"


# --- (가) 공개 상한 뒤 날짜가 나오지 않는다 ---------------------------------------------------------


@pytest.mark.parametrize("pu", ["2024-12-16", "2024-12-19", "2024-12-31"])
def test_every_date_in_response_is_on_or_before_public_until(pu):
    got = comparisons_from(alert(), MASTER, f01_until(pu), pu)
    found = dates_in(got)
    assert found and max(found) <= pu


def test_peers_hide_facilities_not_started_and_unknown_period_end():
    pu = "2024-12-16"
    got = comparisons_from(alert(), MASTER, f01_until(pu), pu)
    peers = got["peers_same_day"]
    assert [f["facility_id"] for f in peers["facilities"]] == ["F1", "F2"]  # F3 는 기간 시작이 상한 뒤
    valid_to = {f["facility_id"]: f["valid_to"] for f in peers["facilities"]}
    assert valid_to == {"F1": None, "F2": None}  # 둘 다 기간 끝(2026-12-31·2024-12-31)이 상한 뒤
    assert got["before_after"]["facility"]["valid_to"] is None
    day = next(x for x in peers["by_date"] if x["date"] == "2024-12-13")
    assert day["facilities_by_status"] == {"행 없음": ["F1"], "0값": ["F2"]}


def test_previous_same_length_is_event_length_before_start():
    pu = "2024-12-16"
    got = comparisons_from(alert(), MASTER, f01_until(pu), pu)
    same = got["previous_same_length"]
    assert same["window_days"] == 5
    seg = same["segment"]
    assert (seg["name"], seg["start"], seg["end"], seg["sum_kwh"], seg["sum_complete"]) == (
        "before", "2024-12-07", "2024-12-11", 50, True,
    )  # fmt: skip


def test_previous_same_length_is_capped_at_31_days():
    pu = "2024-12-31"
    long = {**alert(end="2024-12-16"), "시작": "2024-11-01", "해당일자": ["2024-11-01"]}
    got = comparisons_from(long, MASTER, f01_until(pu), pu)
    assert got["previous_same_length"]["window_days"] == 31


# --- (나) 상한이 모든 날짜 뒤이면 일반 모드 계산과 같다 ---------------------------------------------


def test_same_as_general_mode_when_everything_is_published():
    pu = "2026-12-31"  # 모든 설비 기간 끝 이후 → 가리는 값 없음
    f01 = f01_until("2024-12-31")
    a = alert()
    got = comparisons_from(a, MASTER, f01, pu)
    store = replay_compare._Store(a)
    strip = lambda x: {k: v for k, v in x.items() if k not in COMPARE_META}  # noqa: E731

    want = strip(period_from(store, MASTER, f01, {}, AID, 7))
    for seg in want["segments"]:
        if seg["name"] == "after":
            seg["unpublished_days"] = 0
    want["limitations"] = [*want["limitations"], replay_compare.REPLAY_LIMITATION]
    assert got["before_after"] == want

    same = period_from(store, MASTER, f01, {}, AID, 5)
    assert got["previous_same_length"] == {"window_days": 5, "segment": same["segments"][0]}
    assert got["peers_same_day"] == strip(facility_from(store, MASTER, f01, {}, AID))


def test_rejects_inputs_after_public_until():
    pu = "2024-12-16"
    with pytest.raises(ValueError, match="01에 공개 상한"):
        comparisons_from(alert(), MASTER, f01_until("2024-12-17"), pu)
    with pytest.raises(ValueError, match="알림 날짜가 공개 상한"):
        comparisons_from(alert(end="2024-12-17"), MASTER, f01_until(pu), pu)


def test_segment_stats_accepts_empty_day_list():
    seg = segment_stats("F1", [], MASTER, {})
    assert seg == {
        "start": None,
        "end": None,
        "calendar_days": 0,
        "expected_days": 0,
        "valid_days": 0,
        "status_counts": {},
        "sum_kwh": None,
        "sum_complete": False,
        "not_comparable_reason": "구간에 날짜가 없음",
        "days": [],
    }


# --- DB 읽기(가짜 연결) ----------------------------------------------------------------------------

SHA = "a" * 64
CLOCK = (3, D("2024-12-17"), D("2024-12-16"), SHA)


def main_row(found=AID):
    if found is None:
        return (*CLOCK, *([None] * 10))
    days = list(iter_days("2024-12-12", "2024-12-16"))
    gen = [["F1", d, "10", "100", "N"] for d in iter_days("2024-11-11", "2024-12-11")]
    gen += [["F2", d, None if d == "2024-12-14" else "5", None, None] for d in iter_days("2024-11-11", "2024-12-16")]
    return (
        *CLOCK,
        found,
        "MISSING_ROW",
        "발전량 행 없음",
        "주의",
        "F1",
        "설비1",
        D("2024-12-12"),
        D("2024-12-16"),
        days,
        gen,
    )


class FakeConn:
    def __init__(self, main, manifest_sha=SHA, active="L1"):
        self.main, self.manifest_sha, self.active = main, manifest_sha, active
        self.calls, self._last = [], None

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        self._last = sql

    def fetchone(self):
        if self._last == SQL:
            return self.main
        if "pipeline.active_load" in self._last:
            return (self.active,)
        if "SELECT manifest FROM pipeline.loads" in self._last:
            return ([{"file": MASTER_FILE, "sha256": self.manifest_sha}],)
        raise AssertionError(self._last)

    def fetchall(self):
        assert "provided.facilities" in self._last, self._last
        return [(r,) for r in MASTER_ROWS]


@pytest.fixture(autouse=True)
def _fresh_cache():
    replay_compare._LOADS.clear()
    yield
    replay_compare._LOADS.clear()


def test_reads_one_statement_and_returns_its_clock():
    conn = FakeConn(main_row())
    got = repository.get_replay_alert_comparisons(conn, AID, load_id="L1")
    assert (got["generation"], got["as_of_date"], got["public_until"], got["load_id"]) == (
        3, D("2024-12-17"), D("2024-12-16"), "L1",
    )  # fmt: skip
    sql, params = conn.calls[0]
    assert sql == SQL and params == {"master": MASTER_FILE, "alert_id": AID, "before": 31, "after": 7}
    assert sum(1 for s, _ in conn.calls if "replay." in s) == 1  # 리플레이 뷰는 한 문장으로만 읽는다
    assert after(got)["unpublished_days"] == 7
    by = {x["date"]: x["facilities_by_status"] for x in got["peers_same_day"]["by_date"]}
    assert by["2024-12-14"] == {"행 없음": ["F1"], "값 결측": ["F2"]}  # DB NULL = 값 결측(0으로 보지 않음)
    assert max(dates_in({k: v for k, v in got.items() if isinstance(v, dict)})) <= "2024-12-16"


def test_load_id_defaults_to_active_service_load(monkeypatch):
    monkeypatch.setattr(repository, "require_load", lambda conn, load_id: None)
    conn = FakeConn(main_row(), active="L9")
    assert repository.get_replay_alert_comparisons(conn, AID)["load_id"] == "L9"


def test_unknown_alert_is_not_found():
    with pytest.raises(AlertNotFoundError):
        repository.get_replay_alert_comparisons(FakeConn(main_row(found=None)), "NOPE", load_id="L1")


def test_not_initialized_replay():
    with pytest.raises(repository.ReplayNotInitializedError):
        repository.get_replay_alert_comparisons(FakeConn(None), AID, load_id="L1")


def test_master_file_must_match_replay_generation():
    with pytest.raises(InputMismatchError, match="00_설비마스터"):
        repository.get_replay_alert_comparisons(FakeConn(main_row(), manifest_sha="b" * 64), AID, load_id="L1")


@pytest.mark.parametrize("days", [0, 32, True, "7"])
def test_before_after_days_range(days):
    with pytest.raises(ValueError):
        repository.get_replay_alert_comparisons(FakeConn(main_row()), AID, load_id="L1", before_after_days=days)
