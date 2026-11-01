from datetime import date
from uuid import uuid4

from watt_be.basis import NORMAL, Clock
from watt_be.report_backfill import anchor_of, backfill_weeks, first_monday, last_sunday, run_backfill
from watt_be.reports import ReportCreated, ReportFailure

REPLAY = Clock("replay", date(2025, 3, 21), date(2025, 3, 20), 1)


def test_week_edges():
    assert last_sunday(date(2025, 2, 28)) == date(2025, 2, 23)  # 금 → 그 전 일요일
    assert last_sunday(date(2025, 2, 23)) == date(2025, 2, 23)  # 일요일은 그날
    assert first_monday(date(2023, 11, 1)) == date(2023, 11, 6)


def test_last_four_weeks_before_anchor():
    weeks = backfill_weeks(date(2025, 2, 28), date(2025, 2, 28))
    assert weeks == [date(2025, 1, 27), date(2025, 2, 3), date(2025, 2, 10), date(2025, 2, 17)]
    assert all(w.weekday() == 0 for w in weeks)


def test_weeks_finished_after_reset_are_added():
    weeks = backfill_weeks(date(2025, 2, 28), date(2025, 3, 20))
    assert weeks[-3:] == [date(2025, 2, 24), date(2025, 3, 3), date(2025, 3, 10)]  # 3/17 주는 아직 안 끝남
    assert len(weeks) == 7


def test_no_week_before_data_start():
    assert backfill_weeks(date(2023, 11, 20), date(2023, 11, 20)) == [date(2023, 11, 6), date(2023, 11, 13)]
    assert backfill_weeks(date(2023, 11, 10), date(2023, 11, 10)) == []


def test_anchor_is_reset_public_until_in_replay():
    assert anchor_of(REPLAY, date(2025, 3, 1)) == date(2025, 2, 28)
    assert anchor_of(REPLAY, None) == date(2025, 3, 20)  # reset 기록을 못 읽으면 지금 상한
    assert anchor_of(NORMAL, None) == NORMAL.public_until


class FakeService:
    def __init__(self, existing=(), failing=()):
        self.existing, self.failing, self.calls = set(existing), set(failing), []

    def create(self, req, user, data_basis, clock):
        self.calls.append((req.kind, req.period_start, req.facility_ids, user, clock))
        if req.period_start in self.failing:
            raise ReportFailure(422, "report_check_failed", "검증 실패")
        return ReportCreated(len(self.calls), uuid4(), req.period_start not in self.existing)


def test_run_backfill_creates_skips_and_keeps_going():
    weeks = [date(2025, 2, 3), date(2025, 2, 10), date(2025, 2, 17)]
    service = FakeService(existing={date(2025, 2, 3)}, failing={date(2025, 2, 10)})
    results = run_backfill(service, REPLAY, weeks, {"mode": "replay"})
    assert [r.status for r in results] == ["skipped_duplicate", "failed", "created"]
    assert results[1].error_code == "report_check_failed" and results[2].document_id == "doc_3"
    assert all(c[0] == "weekly" and c[2] is None and c[3] is None and c[4] is REPLAY for c in service.calls)
