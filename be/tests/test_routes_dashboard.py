from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from watt_be.api_common import get_catalog, get_current_user, get_replay_clock  # noqa: E402
from watt_be.app import create_app  # noqa: E402
from watt_be.catalog import DashboardRequestError, LoadNotAvailable, ReplayNotInitialized  # noqa: E402
from watt_be.replay_clock import ReplayClock  # noqa: E402
from watt_be.users import User  # noqa: E402

SOURCE = {"mode": "replay", "replay_generation": 2, "load_id": None, "public_until": "2025-03-14", "cap_applied": True}


def summary(mode="replay"):  # data get_dashboard_summary 모양(합성 값)
    source = SOURCE | {"mode": mode}
    return {
        "data_basis": {"mode": mode, "as_of_date": "2025-03-15", "public_until": "2025-03-14", "replay_generation": 2},
        "requested_date": "2025-03-14",
        "calc_version": "dash-v1",
        "smp": {"status": "ok", "date": "2025-03-14", "region": "육지", "unit": "원/kWh",
                "weekday_avg": {"value": 110.5, "column": "SMP_주간평균_07to18"},
                "kpx_weighted": {"value": None, "column": "SMP_일가중평균_KPX"},
                "prev": None, "max": {"value": 120.0, "hours": [12]}, "min": {"value": 90.0, "hours": [3, 4]},
                "hourly": [{"hour": h, "value": 100.0} for h in range(1, 25)], "source": source},
        "weather": {"status": "no_data", "date": "2025-03-14", "station": "보령(235)", "last_available": "2025-03-13",
                    "reason": "no_row", "fields": None, "source": source},
    }  # fmt: skip


class FakeCatalog:
    def __init__(self, result=None, fail=None):
        self.result, self.fail, self.calls = result, fail, []

    def dashboard_summary(self, mode, day):
        self.calls.append((mode, day))
        if self.fail:
            raise self.fail
        return self.result or summary(mode)


CLOCK = ReplayClock(2, date(2025, 3, 15), date(2025, 3, 14), datetime(2026, 1, 1, tzinfo=UTC), date(2025, 3, 1))


class FakeReplay:
    def clock(self):
        return CLOCK


def client(catalog, replay=None):
    app = create_app()
    if replay is not None:  # WATT_REPLAY_MODE=on
        app.state.settings = replace(app.state.settings, replay_mode="on")
        app.dependency_overrides[get_replay_clock] = lambda: replay
    app.dependency_overrides[get_catalog] = lambda: catalog
    app.dependency_overrides[get_current_user] = lambda: User(1, "syn", "합성", None)
    return TestClient(app)


def test_replay_mode_passes_data_result_through():
    catalog = FakeCatalog()
    response = client(catalog, FakeReplay()).get("/api/dashboard/summary")
    assert response.status_code == 200 and catalog.calls == [("replay", None)]
    body = response.json()
    assert body["smp"]["min"] == {"value": 90.0, "hours": [3, 4]} and len(body["smp"]["hourly"]) == 24
    assert body["weather"]["status"] == "no_data" and body["weather"]["fields"] is None


def test_off_mode_reads_service_load_and_date_argument():
    catalog = FakeCatalog()
    assert client(catalog).get("/api/dashboard/summary", params={"date": "2025-03-10"}).status_code == 200
    assert catalog.calls == [("normal", date(2025, 3, 10))]


def test_smp_no_data_card_keeps_other_card():
    result = summary()
    result["smp"] = {"status": "no_data", "date": "2025-03-14", "reason": "no_row", "source": SOURCE}
    body = client(FakeCatalog(result), FakeReplay()).get("/api/dashboard/summary").json()
    assert body["smp"]["status"] == "no_data" and body["smp"]["hourly"] is None and body["weather"]["station"]


@pytest.mark.parametrize(
    ("fail", "status", "code"),
    [
        (DashboardRequestError("out_of_range", "공개 상한 뒤"), 422, "out_of_range"),
        (ReplayNotInitialized("v_clock 없음"), 503, "replay_unavailable"),
        (LoadNotAvailable("활성 적재 없음"), 503, "load_unavailable"),
        (RuntimeError("접속 실패"), 503, "data_unavailable"),
    ],
)
def test_errors(fail, status, code):
    response = client(FakeCatalog(fail=fail), FakeReplay()).get("/api/dashboard/summary")
    assert (response.status_code, response.json()["detail"]["error_code"]) == (status, code)


def test_bad_date_and_no_db():
    assert client(FakeCatalog()).get("/api/dashboard/summary", params={"date": "2025-13-01"}).status_code == 422
    response = client(None).get("/api/dashboard/summary")
    assert (response.status_code, response.json()["detail"]["error_code"]) == (503, "data_disabled")


def test_weather_supplement_passes_through():
    sup = {"id": "kma-asos235-2026-v1", "label": "기상청 API 보완(제공 데이터 아님)", "source": "API",
           "rule": "02 규칙", "observed_hours": 23, "missing_hours": ["07"]}  # fmt: skip
    result = summary()
    fields = {k: {"value": 1.0, "reason": None} for k in ("avg_temp_c", "rain_mm")}
    result["weather"] |= {"status": "ok", "reason": None, "fields": fields, "supplement": sup}
    body = client(FakeCatalog(result), FakeReplay()).get("/api/dashboard/summary").json()
    assert body["weather"]["supplement"] == sup and body["weather"]["status"] == "ok"
    plain = client(FakeCatalog(), FakeReplay()).get("/api/dashboard/summary").json()
    assert plain["weather"]["supplement"] is None  # data 가 칸을 안 줘도 null


def test_contract_example_passes_response_model_unchanged():
    import json
    from pathlib import Path

    fake = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달/contract/dashboard_summary_fake.json"
    example = json.loads(fake.read_text(encoding="utf-8"))  # 계약 예시(가짜 값)
    example.pop("_note")
    body = client(FakeCatalog(example), FakeReplay()).get("/api/dashboard/summary").json()
    assert body == example | {"smp": body["smp"]}  # weather 는 그대로
    smp = {k: v for k, v in body["smp"].items() if k != "reason"}  # no_data 사유 칸은 ok 카드에서 null
    assert smp == example["smp"] and body["smp"]["reason"] is None
