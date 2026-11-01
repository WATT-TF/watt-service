"""알림 API(A1·A2·A3): 필터 전달·쪽 나눔·total_all·오류 모양. 데이터 조회는 가짜 카탈로그."""

from datetime import date

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from watt_be.api_common import get_catalog, get_current_user  # noqa: E402
from watt_be.app import create_app  # noqa: E402
from watt_be.catalog import AlertBundle, AlertNotFound, LatestDates, LoadNotAvailable  # noqa: E402
from watt_be.users import User  # noqa: E402

GEN = "2026-01-02T03:04:05+00:00"


def raw(n, type_="ZERO_GEN", fid="XA-PV01", level="확인 요청"):
    return {"alert_id": f"{type_}-{fid}-{n}", "type": type_, "type_label": "합성 유형", "level": level,
            "facility_id": fid, "facility_name": f"합성 {fid}", "period": {"start": f"2025-01-{n:02d}", "end": f"2025-01-{n:02d}"},
            "affected_days": 1}  # fmt: skip


ALL = [raw(n, fid="XA-PV01" if n % 2 else "XB-PV02", level="정보" if n > 10 else "확인 요청") for n in range(1, 13)]


class FakeCatalog:
    def __init__(self, fail=None):
        self.fail, self.calls = fail, []

    def alerts(self, filters):
        self.calls.append(dict(filters))
        if self.fail:
            raise self.fail
        rows = [a for a in ALL if not filters.get("level") or a["level"] == filters["level"]]
        return "load-x", {"generated_at": GEN, "items": rows}

    def latest_dates(self, until):
        return LatestDates("load-x", date(2025, 1, 31), date(2025, 1, 31), None)

    def alert_bundle(self, alert_id):
        if self.fail:
            raise self.fail
        if alert_id != "ZERO_GEN-XA-PV01-1":
            raise AlertNotFound(alert_id)
        detail = {"alert_id": alert_id, "type": "ZERO_GEN", "facility": {"id": "XA-PV01", "name": "합성"},
                  "period": {"start": "2025-01-01", "end": "2025-01-01"}, "summary": {"affected_days": 1}}  # fmt: skip
        seg = {"window_days": 1, "segments": [{"name": "before"}]}
        return AlertBundle("load-x", GEN, detail, seg, seg, {"facilities": []})


def client(catalog):
    app = create_app()
    app.dependency_overrides[get_catalog] = lambda: catalog
    app.dependency_overrides[get_current_user] = lambda: User(1, "syn", "합성", None)
    return TestClient(app)


def test_list_pages_sorted_with_basis_and_scope():
    body = client(FakeCatalog()).get("/api/alarms", params={"page": 2, "size": 5}).json()
    assert body["total"] == body["total_all"] == 12 and body["page"] == 2 and len(body["items"]) == 5
    assert body["items"][0]["period"]["end"] == "2025-01-07"  # 끝날 최근 순 6번째
    assert body["data_basis"]["mode"] == "normal" and body["data_scope"]["load_id"] == "load-x"


def test_list_filters_go_to_data_and_q_is_applied_by_be():
    catalog = FakeCatalog()
    params = [("type", "ZERO_GEN"), ("level", "정보"), ("facility_id", "XA-PV01"),
              ("start", "2025-01-01"), ("end", "2025-01-31"), ("q", "xb-pv")]  # fmt: skip
    body = client(catalog).get("/api/alarms", params=params).json()
    assert catalog.calls[0] == {}  # 유형 확인용 전체 목록(total_all 도 이것으로 센다)
    assert catalog.calls[1] == {"type": ["ZERO_GEN"], "level": "정보", "facility_id": ["XA-PV01"],
                                "start": "2025-01-01", "end": "2025-01-31"}  # fmt: skip
    assert len(catalog.calls) == 2
    assert body["total"] == 1 and body["total_all"] == 12 and body["items"][0]["facility_id"] == "XB-PV02"


def test_unknown_type_or_level_is_422():
    catalog = FakeCatalog()
    response = client(catalog).get("/api/alarms", params=[("type", "ZERO_GEN"), ("type", "ZERO_VALUE")])
    assert response.status_code == 422 and response.json()["detail"]["error_code"] == "bad_request"
    assert "ZERO_VALUE" in response.json()["detail"]["message"] and catalog.calls == [{}]  # 거른 조회는 하지 않음
    level = client(FakeCatalog()).get("/api/alarms/summary", params={"level": "check"})
    assert level.status_code == 422


def test_basis_has_latest_data_dates():
    body = client(FakeCatalog()).get("/api/alarms/summary").json()
    assert body["data_basis"]["latest_data_dates"] == {"generation": "2025-01-31", "smp": "2025-01-31", "weather": None}


def test_summary_uses_same_filters():
    body = client(FakeCatalog()).get("/api/alarms/summary", params={"level": "정보"}).json()
    assert body["total"] == 2 and body["by_level"] == {"정보": 2} and body["top_facility"]["count"] == 1


@pytest.mark.parametrize(
    ("params", "code"),
    [({"end": "2099-01-01"}, "out_of_range"), ({"start": "2025-02-01", "end": "2025-01-01"}, "bad_request")],
)
def test_bad_period_is_422_without_data_call(params, code):
    catalog = FakeCatalog()
    response = client(catalog).get("/api/alarms", params=params)
    assert response.status_code == 422 and response.json()["detail"]["error_code"] == code and catalog.calls == []


@pytest.mark.parametrize(
    ("fail", "status", "code"),
    [
        (LoadNotAvailable("미지정"), 503, "load_unavailable"),
        (ValueError("알 수 없는 필터"), 422, "bad_request"),
        (RuntimeError("db"), 503, "data_unavailable"),
    ],
)
def test_data_errors_map_to_error_shape(fail, status, code):
    response = client(FakeCatalog(fail)).get("/api/alarms/summary")
    assert response.status_code == status and response.json()["detail"]["error_code"] == code


def test_detail_and_not_found():
    c = client(FakeCatalog())
    body = c.get("/api/alarms/ZERO_GEN-XA-PV01-1").json()
    assert body["alarm"]["id"] == "ZERO_GEN-XA-PV01-1" and body["recheck"] is None and body["note"] is None
    assert body["comparisons"]["previous_same_length"]["segment"] == {"name": "before"}
    missing = c.get("/api/alarms/NOPE")
    assert missing.status_code == 404 and missing.json()["detail"]["error_code"] == "not_found"


def test_no_db_is_503_data_disabled():
    response = client(None).get("/api/alarms")
    assert response.status_code == 503 and response.json()["detail"]["error_code"] == "data_disabled"
