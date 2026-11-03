import json
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from watt_be.api_common import get_catalog, get_current_user, get_replay_clock  # noqa: E402
from watt_be.app import create_app  # noqa: E402
from watt_be.catalog import LoadNotAvailable, ReplayNotInitialized, SmpOverviewRequestError  # noqa: E402
from watt_be.replay_clock import ReplayClock  # noqa: E402
from watt_be.users import User  # noqa: E402

URL = "/api/smp/overview"
FAKE = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달/contract/smp_overview_fake.json"


def example():  # 계약 예시(가짜 값) = data get_smp_overview 모양
    body = json.loads(FAKE.read_text(encoding="utf-8"))
    body.pop("_note")
    return body


class FakeCatalog:
    def __init__(self, result=None, fail=None):
        self.result, self.fail, self.calls = result, fail, []

    def smp_overview(self, mode, smp_kind, start, end, facility_ids):
        self.calls.append((mode, smp_kind, start, end, facility_ids))
        if self.fail:
            raise self.fail
        return self.result or example()


CLOCK = ReplayClock(2, date(2025, 3, 15), date(2025, 3, 14), datetime(2026, 1, 1, tzinfo=UTC), date(2025, 3, 1))


class FakeReplay:
    def clock(self):
        return CLOCK


def client(catalog, replay=None, *, login=True):
    app = create_app()
    if replay is not None:  # WATT_REPLAY_MODE=on
        app.state.settings = replace(app.state.settings, replay_mode="on")
        app.dependency_overrides[get_replay_clock] = lambda: replay
    app.dependency_overrides[get_catalog] = lambda: catalog
    if login:
        app.dependency_overrides[get_current_user] = lambda: User(1, "syn", "합성", None)
    return TestClient(app)


def test_contract_example_passes_response_model_unchanged():
    response = client(FakeCatalog(), FakeReplay()).get(URL)
    assert response.status_code == 200 and response.json() == example()


def test_replay_mode_defaults():
    catalog = FakeCatalog()
    assert client(catalog, FakeReplay()).get(URL).status_code == 200
    assert catalog.calls == [("replay", "weekday_avg", None, None, None)]


def test_off_mode_and_arguments():
    catalog = FakeCatalog()
    params = [("smp_kind", "max"), ("start", "2025-06-01"), ("end", "2025-06-30")]
    params += [("facility_ids", "BR-PV01"), ("facility_ids", "BR-PV03")]
    assert client(catalog).get(URL, params=params).status_code == 200
    assert catalog.calls == [("normal", "max", date(2025, 6, 1), date(2025, 6, 30), ["BR-PV01", "BR-PV03"])]


def test_no_data_passes_through():
    result = example() | {"status": "no_data", "reason": "no_row", "summary": None, "daily": [], "prev_daily": []}
    result |= {"monthly": [], "top5": [], "bottom5": [], "hourly": []}
    result["yoy"] |= {"status": "no_data", "reason": "no_current", "mean": None, "change_pct": None}
    result["settlement"] |= {"status": "no_data", "total_won": None, "observed_days": 0}
    body = client(FakeCatalog(result), FakeReplay()).get(URL).json()
    assert body["status"] == "no_data" and body["summary"] is None and body["settlement"]["total_won"] is None


@pytest.mark.parametrize(
    ("fail", "status", "code"),
    [
        (SmpOverviewRequestError("out_of_range", "공개 상한 뒤"), 422, "out_of_range"),
        (SmpOverviewRequestError("bad_period", "시작 > 끝"), 422, "bad_period"),
        (SmpOverviewRequestError("unknown_facility", "BR-PV99"), 422, "unknown_facility"),
        (ReplayNotInitialized("v_clock 없음"), 503, "replay_unavailable"),
        (LoadNotAvailable("활성 적재 없음"), 503, "load_unavailable"),
        (RuntimeError("접속 실패"), 503, "data_unavailable"),
    ],
)
def test_errors(fail, status, code):
    response = client(FakeCatalog(fail=fail), FakeReplay()).get(URL)
    assert (response.status_code, response.json()["detail"]["error_code"]) == (status, code)


def test_bad_arguments_no_db_and_login():
    catalog = FakeCatalog()
    assert client(catalog).get(URL, params={"smp_kind": "jeju"}).status_code == 422
    assert client(catalog).get(URL, params={"start": "2025-13-01"}).status_code == 422
    assert catalog.calls == []  # 형식 오류는 data 를 부르기 전에 막는다
    response = client(None).get(URL)
    assert (response.status_code, response.json()["detail"]["error_code"]) == (503, "data_disabled")
    assert client(FakeCatalog(), login=False).get(URL).status_code == 401
