"""운영보고서 자동 생성(report-backfill, BE 전달 자료 2-1절). 화면 버튼 없이 be 명령으로 돈다.

범위(11/01 합의): 기준점 이하로 끝난 마지막 4주 + 기준점 뒤 공개 상한까지 새로 끝난 주 전부.
- 기준점 = 리플레이면 이 세대를 만든 reset 의 공개 상한(reset 기준일 − 1), 비상 경로(off)면 지금 공개 상한
- 주 = 월요일~일요일. 데이터 첫 월요일보다 앞선 주는 만들지 않는다
- 월간(직전 1개월)은 본문 함수(P3-D04)가 생긴 뒤 붙인다
같은 주를 다시 돌려도 고유 키가 같아 새로 만들지 않는다(skipped_duplicate). 리플레이를 advance 한 뒤 다시 돌리면 새로 끝난 주만 생긴다.

사용: python -m watt_be.report_backfill [--dry-run]   (공용 api 컨테이너: make report-backfill)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any

from . import basis
from .basis import Clock
from .reports import ReportFailure, ReportRequest, ReportService

log = logging.getLogger("watt_be")
LOOKBACK_WEEKS = 4


def last_sunday(day: date) -> date:
    """day 이하의 마지막 일요일(그 주가 끝난 날)."""
    return day - timedelta(days=(day.weekday() + 1) % 7)


def first_monday(day: date) -> date:
    """day 이상의 첫 월요일."""
    return day + timedelta(days=(7 - day.weekday()) % 7)


def backfill_weeks(anchor: date, public_until: date, data_start: date = basis.DATA_START,
                   lookback: int = LOOKBACK_WEEKS) -> list[date]:  # fmt: skip
    """만들 주의 시작일(월요일) 목록, 오래된 순. 모두 public_until 이하로 끝난 주다."""
    start = max(last_sunday(anchor) - timedelta(days=7 * lookback - 1), first_monday(data_start))
    end = last_sunday(public_until)  # anchor 는 늘 public_until 이하(reset 뒤로만 진행)
    weeks, monday = [], start
    while monday + timedelta(days=6) <= end:
        weeks.append(monday)
        monday += timedelta(days=7)
    return weeks


def anchor_of(clock: Clock, reset_as_of: date | None) -> date:
    """기준점. 리플레이 reset 기준일을 모르면(v_runs 없음) 지금 공개 상한."""
    if clock.replay and reset_as_of is not None:
        return reset_as_of - timedelta(days=1)
    return clock.public_until


@dataclass(frozen=True)
class WeekResult:
    period_start: str
    status: str  # created | skipped_duplicate | failed
    document_id: str | None = None
    error_code: str | None = None


def run_backfill(
    service: ReportService, clock: Clock, weeks: Sequence[date], data_basis: dict[str, Any]
) -> list[WeekResult]:
    """주마다 자동 보고서(user=None). 한 주가 실패해도 다음 주로 간다(실패는 실행 기록에도 남는다)."""
    results = []
    for monday in weeks:
        try:
            made = service.create(ReportRequest("weekly", monday, None), None, data_basis, clock)
        except ReportFailure as exc:
            results.append(WeekResult(monday.isoformat(), "failed", error_code=exc.code))
            continue
        status = "created" if made.created else "skipped_duplicate"
        results.append(WeekResult(monday.isoformat(), status, f"doc_{made.document_id}"))
    return results


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="report-backfill", description="운영보고서 자동 생성(주간)")
    parser.add_argument("--dry-run", action="store_true", help="만들 주만 보여 주고 끝낸다")
    args = parser.parse_args(argv)

    from .catalog import PgDataCatalog
    from .replay_clock import PgReplayClock, ReplayUnavailable
    from .report_alerts import PgReportAlerts
    from .report_store import PgReportStore
    from .settings import load_settings

    settings = load_settings()
    if not settings.db.enabled:
        print("REPORT_BACKFILL_FAILED: DB 설정 없음(WATT_APP_DB_PASSWORD)", file=sys.stderr)
        return 2
    clock, reset_as_of = basis.NORMAL, None
    if settings.replay_mode == "on":
        try:
            state = PgReplayClock(settings.db).clock()
        except ReplayUnavailable as exc:
            print(f"REPORT_BACKFILL_FAILED: {exc}", file=sys.stderr)
            return 2
        clock, reset_as_of = basis.replay_clock(state), state.reset_as_of
    weeks = backfill_weeks(anchor_of(clock, reset_as_of), clock.public_until)
    summary: dict[str, Any] = {"mode": clock.mode, "as_of_date": clock.as_of_date.isoformat(),
                               "public_until": clock.public_until.isoformat(),
                               "replay_generation": clock.replay_generation,
                               "weeks": [w.isoformat() for w in weeks]}  # fmt: skip
    if args.dry_run:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    service = ReportService(PgReportStore(settings.db), PgReportAlerts(settings.db))
    data_basis = basis.current_basis(PgDataCatalog(settings.db), clock)
    results = run_backfill(service, clock, weeks, data_basis)
    counts = {s: sum(r.status == s for r in results) for s in ("created", "skipped_duplicate", "failed")}
    summary |= {"counts": counts, "results": [asdict(r) for r in results]}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("REPORT_BACKFILL_OK" if counts["failed"] == 0 else "REPORT_BACKFILL_PARTIAL", file=sys.stderr)
    return 0 if counts["failed"] == 0 else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    raise SystemExit(main())
