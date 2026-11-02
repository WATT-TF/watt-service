from datetime import date

from watt_be.basis import NORMAL, PUBLIC_UNTIL, Clock, current_basis, data_basis
from watt_be.catalog import LatestDates

REPLAY = Clock("replay", date(2025, 3, 15), date(2025, 3, 14), 2)


class FakeCatalog:
    def __init__(self, fail=False):
        self.until, self.fail = [], fail

    def latest_dates(self, until):
        self.until.append(until)
        if self.fail:
            raise OSError("db down")
        return LatestDates("load-x", until, until, None)


def test_data_basis_follows_clock():
    basis = data_basis(REPLAY, None)
    assert (basis["mode"], basis["as_of_date"], basis["public_until"], basis["replay_generation"]) == (
        "replay", "2025-03-15", "2025-03-14", 2)  # fmt: skip
    assert data_basis(NORMAL, None)["public_until"] == PUBLIC_UNTIL.isoformat()


def test_current_basis_counts_latest_dates_up_to_public_until():
    catalog = FakeCatalog()
    basis = current_basis(catalog, REPLAY)
    assert catalog.until == [date(2025, 3, 14)] and basis["latest_data_dates"]["generation"] == "2025-03-14"


def test_current_basis_keeps_going_when_dates_fail():
    assert current_basis(FakeCatalog(fail=True), REPLAY)["latest_data_dates"]["generation"] is None
