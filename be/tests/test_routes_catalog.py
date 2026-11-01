from datetime import date

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from watt_be.api_common import get_catalog, get_current_user  # noqa: E402
from watt_be.app import create_app  # noqa: E402
from watt_be.basis import AS_OF_DATE, PUBLIC_UNTIL  # noqa: E402
from watt_be.catalog import Facility, LatestDates, LoadNotAvailable  # noqa: E402
from watt_be.users import User  # noqa: E402


class FakeCatalog:
    def __init__(self, fail=None):
        self.fail, self.until = fail, []

    def facilities(self, until):
        self.until.append(until)
        if self.fail:
            raise self.fail
        return [Facility("XA-PV01", "합성 1호", "합성본부", 100.5, date(2024, 1, 1), date(2024, 12, 31))]

    def latest_dates(self, until):
        if self.fail:
            raise self.fail
        return LatestDates("load-x", date(2024, 12, 31), date(2024, 12, 30), None)


def client(catalog):
    app = create_app()
    app.dependency_overrides[get_catalog] = lambda: catalog
    app.dependency_overrides[get_current_user] = lambda: User(1, "syn", "합성", None)
    return TestClient(app)


def test_facilities_read_until_public_until():
    catalog = FakeCatalog()
    body = client(catalog).get("/api/facilities").json()
    assert body["items"] == [
        {"facility_id": "XA-PV01", "name": "합성 1호", "region": "합성본부", "capacity_kw": 100.5,
         "data_start": "2024-01-01", "data_end": "2024-12-31"}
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
