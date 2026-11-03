from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from watt_be.api_common import get_catalog, get_current_user, get_replay_clock  # noqa: E402
from watt_be.app import create_app  # noqa: E402
from watt_be.basis import AS_OF_DATE, PUBLIC_UNTIL  # noqa: E402
from watt_be.catalog import Facility, LatestDates, LoadNotAvailable  # noqa: E402
from watt_be.replay_clock import ReplayClock, ReplayUnavailable  # noqa: E402
from watt_be.users import User  # noqa: E402


class FakeCatalog:
    def __init__(self, fail=None):
        self.fail, self.until = fail, []

    def facilities(self, until):
        self.until.append(until)
        if self.fail:
            raise self.fail
        return [
            Facility("XA-PV01", "합성 1호", "합성본부", 100.5, date(2024, 1, 1), date(2024, 12, 31), date(2024, 12, 30))
        ]

    def latest_dates(self, until):
        if self.fail:
            raise self.fail
        return LatestDates("load-x", date(2024, 12, 31), date(2024, 12, 30), None)


CLOCK = ReplayClock(2, date(2025, 3, 15), date(2025, 3, 14), datetime(2026, 1, 1, tzinfo=UTC), date(2025, 3, 1))


class FakeReplay:
    def __init__(self, fail=False):
        self.fail = fail

    def clock(self):
        if self.fail:
            raise ReplayUnavailable("리플레이 세대가 없습니다(reset 전)")
        return CLOCK


def client(catalog, replay=None):
    app = create_app()
    if replay is not None:  # WATT_REPLAY_MODE=on
        app.state.settings = replace(app.state.settings, replay_mode="on")
        app.dependency_overrides[get_replay_clock] = lambda: replay
    app.dependency_overrides[get_catalog] = lambda: catalog
    app.dependency_overrides[get_current_user] = lambda: User(1, "syn", "합성", None)
    return TestClient(app)


def test_status_replay_mode_reads_clock():
    catalog = FakeCatalog()
    body = client(catalog, FakeReplay()).get("/api/status").json()
    basis = body["data_basis"]
    assert (basis["mode"], basis["as_of_date"], basis["public_until"], basis["replay_generation"]) == (
        "replay", "2025-03-15", "2025-03-14", 2)  # fmt: skip
    assert body["replay"] == {"generation": 2, "as_of_date": "2025-03-15", "public_until": "2025-03-14",
                              "updated_at": "2026-01-01T00:00:00+00:00", "reset_as_of": "2025-03-01"}  # fmt: skip


def test_facilities_in_replay_are_cut_at_replay_public_until():
    catalog = FakeCatalog()
    client(catalog, FakeReplay()).get("/api/facilities")
    assert catalog.until == [date(2025, 3, 14)]


def test_replay_on_without_clock_is_503_not_silent_normal():
    response = client(FakeCatalog(), FakeReplay(fail=True)).get("/api/status")
    assert (response.status_code, response.json()["detail"]["error_code"]) == (503, "replay_unavailable")


def test_facilities_read_until_public_until():
    catalog = FakeCatalog()
    body = client(catalog).get("/api/facilities").json()
    assert body["items"] == [
        {"facility_id": "XA-PV01", "name": "합성 1호", "region": "합성본부", "capacity_kw": 100.5,
         "capacity_record_date": "2024-12-30", "data_start": "2024-01-01", "data_end": "2024-12-31"}
    ]  # fmt: skip
    assert catalog.until == [PUBLIC_UNTIL]


def test_status_normal_mode():
    body = client(FakeCatalog()).get("/api/status").json()
    basis = body["data_basis"]
    assert body["replay"] is None and basis["mode"] == "normal" and basis["replay_generation"] is None
    assert basis["as_of_date"] == AS_OF_DATE.isoformat() and basis["public_until"] == PUBLIC_UNTIL.isoformat()
    assert basis["latest_data_dates"] == {"generation": "2024-12-31", "smp": "2024-12-30", "weather": None}


def test_status_without_db_still_answers():
    body = client(None).get("/api/status").json()
    assert body["data_basis"]["latest_data_dates"] == {"generation": None, "smp": None, "weather": None}


@pytest.mark.parametrize(
    ("fail", "code"), [(LoadNotAvailable("적재 없음"), "load_unavailable"), (OSError("db down"), "data_unavailable")]
)
def test_data_errors_are_503(fail, code):
    c = client(FakeCatalog(fail=fail))
    for path in ("/api/facilities", "/api/status"):
        response = c.get(path)
        assert response.status_code == 503 and response.json()["detail"]["error_code"] == code


def test_facilities_without_db_is_503():
    response = client(None).get("/api/facilities")
    assert response.status_code == 503 and response.json()["detail"]["error_code"] == "data_disabled"
