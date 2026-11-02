"""운영보고서 주간 본문 — 합성 제공 폴더(`report_dir`, 값은 모두 지어낸 값)로 규칙을 확인한다.

기대값은 테스트 안에서 합성 행으로 따로 계산한다(본문 코드의 함수를 쓰지 않는다).
"""

from __future__ import annotations

import importlib.util
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import jsonschema
import pytest

from watt_data.paths import find_data_dir
from watt_data.report import AlertDay, AlertSnapshot, ReportRequestError, build_report_body
from watt_data.report.inputs import load_report_data

SCHEMA = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달/contract/report_body.schema.json"
WEEK = "2024-05-06"
END = date(2024, 5, 12)
EMPTY = AlertSnapshot("monitoring", "TEST-LOAD", None, "test-rule", ())


def body(report_dir, alerts=EMPTY, **kw):
    return build_report_body("weekly", kw.pop("start", WEEK), alerts=alerts, data_dir=report_dir, **kw)


def _contract_checker():
    """계약 검증기(`contract/validate_examples.py`): 금지 표현·'추정' 표기·평균 종류·집계 연결·고유 키."""
    spec = importlib.util.spec_from_file_location("validate_examples", SCHEMA.parent / "validate_examples.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.check


def schema_errors(doc) -> list[str]:
    """계약 스키마 오류 + 계약 검증기 오류(P3-D03 완료 조건: validate_examples.py 기준)."""
    validator = jsonschema.Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    errors = [f"{list(e.path)}: {e.message}" for e in validator.iter_errors(doc)]
    return errors or _contract_checker()(doc)


def csv_rows(report_dir, name):
    import csv

    path = next(Path(report_dir).glob(f"{name}_*.csv"))
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def test_schema_valid(report_dir):
    assert schema_errors(body(report_dir)) == []


def test_cut_has_no_rows_after_end(report_dir):
    data = load_report_data(report_dir).cut(END)
    assert data.until == END
    for rows in (data.generation, data.weather, data.smp, data.integrated):
        assert rows and max(r.day for r in rows) <= END


def test_future_rows_never_used(report_dir):
    """BR-PV07은 종료일 뒤에만 기록이 있다(큰 값). 대상·합계·용량 어디에도 나오면 안 된다."""
    doc = body(report_dir)
    assert "BR-PV07" not in doc["facilities"]["ids"]
    expected_kwh = sum(
        Decimal(r["발전량_kWh"])
        for r in csv_rows(report_dir, "01")
        if "2024-05-06" <= r["일자"] <= "2024-05-12" and r["설비ID"] != "BR-PV07"
    )
    assert Decimal(str(doc["kpis"][0]["value"]["value"])) * 1000 == expected_kwh
    pv01 = next(f for f in doc["facility_table"] if f["facility_id"] == "BR-PV01")
    assert pv01["capacity"]["value"] == 110 and pv01["capacity_record_date"] == "2024-05-12"  # 120(종료일 뒤)이 아님
    assert next(c for c in doc["verification"] if c["check"] == "future_data_block")["result"] == "pass"


def test_facility_rule_first_record(report_dir):
    doc = body(report_dir)
    assert doc["facilities"]["ids"] == ["BR-PV01", "BR-PV06", "SB-PV01"]  # 00 순서, 종료일까지 첫 기록
    assert doc["facilities"]["label"] == "3기(종료일까지 기록 확인)"
    rows = {f["facility_id"]: f for f in doc["facility_table"]}
    assert (rows["BR-PV06"]["days_expected"], rows["BR-PV06"]["missing_days"]) == (5, 0)  # 첫 기록 전은 누락 아님
    assert rows["BR-PV06"]["name"] == "가6원본"  # 사업현황 미등재 → 원본 설비명
    assert rows["SB-PV01"]["hq"] == "신보령"
    daily = {d["date"]: d for d in doc["daily"]}
    assert daily["2024-05-06"]["facilities_expected"] == 2
    assert (daily["2024-05-08"]["facilities_recorded"], daily["2024-05-08"]["facilities_expected"]) == (2, 3)


def test_missing_and_zero_counted_separately(report_dir):
    doc = body(report_dir)
    sb = next(f for f in doc["facility_table"] if f["facility_id"] == "SB-PV01")
    assert (sb["days_recorded"], sb["missing_days"], sb["zero_days"]) == (6, 1, 1)
    assert doc["checks"]["missing_rows"]["items"] == [{"facility_id": "SB-PV01", "date": "2024-05-08"}]
    assert doc["checks"]["zero_records"]["items"] == [{"facility_id": "SB-PV01", "date": "2024-05-09"}]
    daily = {d["date"]: d for d in doc["daily"]}
    assert "missing_row" in daily["2024-05-08"]["flags"] and "zero_record" in daily["2024-05-09"]["flags"]


def test_records_are_facility_days(report_dir):
    """기록 설비·일 = 행 수(0 기록 포함), 기대 = 첫 기록일 이후 날짜 수 합 = 기록 + 행 누락(계약 checks.records)."""
    doc = body(report_dir)
    rec, table = doc["checks"]["records"], doc["facility_table"]
    assert rec == {
        "recorded": sum(r["days_recorded"] for r in table),
        "expected": sum(r["days_expected"] for r in table),
    }
    assert rec["expected"] - rec["recorded"] == doc["checks"]["missing_rows"]["facility_days"]
    assert doc["checks"]["zero_records"]["facility_days"] <= rec["recorded"]
    assert sum(d["facilities_recorded"] for d in doc["daily"]) == rec["recorded"]
    assert sum(d["facilities_expected"] for d in doc["daily"]) == rec["expected"]


def test_capacity_change_inside_period_only(report_dir):
    changes = body(report_dir)["checks"]["capacity_changes"]
    assert changes["count"] == 1
    item = changes["items"][0]
    assert (item["facility_id"], item["date"], item["from"]["value"], item["to"]["value"]) == (
        "BR-PV01",
        "2024-05-10",
        100,
        110,
    )


def test_new_facility_compared_on_common_facilities(report_dir):
    doc = body(report_dir)
    assert doc["comparisons"][0]["common_facility_ids"] == ["BR-PV01", "SB-PV01"]
    gen = doc["kpis"][0]
    cmp = gen["compare"][0]
    assert cmp["facility_basis"] == "common"
    rows = csv_rows(report_dir, "01")

    def total(lo, hi):
        return sum(
            Decimal(r["발전량_kWh"]) for r in rows if lo <= r["일자"] <= hi and r["설비ID"] in ("BR-PV01", "SB-PV01")
        )

    now, before = total("2024-05-06", "2024-05-12"), total("2024-04-29", "2024-05-05")
    assert Decimal(str(cmp["current"]["value"])) * 1000 == now
    assert Decimal(str(cmp["value"]["value"])) * 1000 == before
    assert cmp["change"]["value"] == pytest.approx(float((now / before - 1) * 100))
    pv06 = next(f for f in doc["facility_table"] if f["facility_id"] == "BR-PV06")
    assert pv06["change"]["display"] == "비교 불가"
    assert "설비 2기 기준" in doc["summary_sentences"][0]


def test_settlement_is_sum_of_daily_products(report_dir):
    """추정 정산액 = Σ(일별 발전량 × 그날 SMP 주간평균). 반올림하지 않는다(README 60행)."""
    smp = {r["일자"]: Decimal(r["SMP_주간평균_07to18"]) for r in csv_rows(report_dir, "03")}
    expected = sum(
        Decimal(r["발전량_kWh"]) * smp[r["일자"]]
        for r in csv_rows(report_dir, "01")
        if "2024-05-06" <= r["일자"] <= "2024-05-12" and r["설비ID"] != "BR-PV07"
    )
    kpi = next(k for k in body(report_dir)["kpis"] if k["key"] == "settlement")
    assert kpi["value"]["value"] == pytest.approx(float(expected), abs=1e-6)
    assert kpi["label"] == "추정 정산액" and kpi["label_note"] == "주간 SMP 기준 근사"


def test_caveats_only_when_applicable(report_dir):
    doc = body(report_dir)
    codes = [c["code"] for c in doc["limits"]["caveats"]]
    assert codes == ["SHORT_HISTORY_FACILITY", "ESTIMATED_SETTLEMENT", "CAPACITY_FACTOR_SIMPLE", "ZERO_OR_MISSING_DAYS"]
    short = next(c for c in doc["limits"]["caveats"] if c["code"] == "SHORT_HISTORY_FACILITY")
    assert short["text"] == "BR-PV06은 2024-05-08부터 기록이 있습니다."
    assert doc["limits"]["partial_weather_days"] == ["2024-05-07"]
    daily = {d["date"]: d for d in doc["daily"]}
    assert daily["2024-05-07"]["irradiance"]["status"] == "missing"


def test_hidden_daily_section_drops_weather_use(report_dir):
    doc = body(report_dir, sections=["facility"])
    assert doc["sections"] == {
        "included": ["facility"],
        "excluded": ["daily"],
        "always": ["summary", "header_basis", "checks", "basis_detail", "limits", "sources"],
    }
    assert doc["limits"]["partial_weather_days"] == []
    assert not any(s["file"].startswith("02_") for s in doc["sources"]["files"])
    assert not any("ASOS" in t for t in doc["limits"]["fixed"])
    assert schema_errors(doc) == []


def test_facility_subset_and_unknown(report_dir):
    doc = body(report_dir, facility_ids=["SB-PV01"])
    assert doc["facilities"]["ids"] == ["SB-PV01"] and doc["title"].startswith("신보령 태양광 주간 운영보고서")
    with pytest.raises(ReportRequestError) as err:
        body(report_dir, facility_ids=["BR-PV07"])
    assert err.value.code == "facility_invalid"


@pytest.mark.parametrize(
    ("start", "kw", "code"),
    [
        ("2024-05-07", {}, "period_invalid"),  # 월요일 아님
        ("2023-10-30", {}, "out_of_range"),  # 데이터 기간 전에 걸침
        ("2024-05-06", {"mode": "replay", "as_of": "2024-05-10"}, "period_incomplete"),  # 공개 상한 05-09
        ("2024-05-13", {"mode": "replay", "as_of": "2024-05-10"}, "out_of_range"),
    ],
)
def test_period_errors(report_dir, start, kw, code):
    alerts = AlertSnapshot("replay", None, 1, "r", ()) if kw.get("mode") == "replay" else EMPTY
    with pytest.raises(ReportRequestError) as err:
        body(report_dir, alerts=alerts, start=start, **kw)
    assert err.value.code == code


def test_replay_basis(report_dir):
    snap = AlertSnapshot("replay", None, 7, "r", ())
    doc = body(report_dir, alerts=snap, mode="replay", as_of="2024-05-13")
    assert doc["basis"]["data_until"] == "2024-05-12"
    assert doc["basis"]["alerts"] == {
        "source": "replay",
        "load_id": None,
        "replay_generation": 7,
        "rule_version": "r",
        "external_data": False,
    }


def test_report_key_changes_with_sections(report_dir):
    a, b = body(report_dir)["basis"]["report_key"], body(report_dir, sections=["daily"])["basis"]["report_key"]
    assert a != b and a == body(report_dir)["basis"]["report_key"]


def test_alerts_recounted_at_end_date(report_dir):
    d = date.fromisoformat
    days = [
        *(AlertDay("ZERO_GEN-BR-PV01-2024-05-11", "ZERO_GEN", "BR-PV01", d(f"2024-05-{n}")) for n in (11, 12, 13, 14)),
        *(
            AlertDay("UNIT_CORRECTED-SB-PV01-2024-05-01", "UNIT_CORRECTED", "SB-PV01", d(f"2024-05-0{n}"))
            for n in range(1, 8)
        ),
        AlertDay("MISSING_ROW-SB-PV01-2024-05-13", "MISSING_ROW", "SB-PV01", d("2024-05-13")),  # 종료일 뒤
        AlertDay("LOW_EFFICIENCY-BR-PV01-2024-05-10", "LOW_EFFICIENCY", "BR-PV01", d("2024-05-10")),
    ]
    doc = body(report_dir, alerts=AlertSnapshot("monitoring", "L", None, "r", tuple(days)))
    items = {a["alert_id"]: a for a in doc["checks"]["alerts"]["items"]}
    zero = items["ZERO_GEN-BR-PV01-2024-05-11"]
    assert (zero["end"], zero["days_in_period"], zero["days_total"]) == ("2024-05-12", 2, 2)
    unit = items["UNIT_CORRECTED-SB-PV01-2024-05-01"]
    assert (unit["start"], unit["days_in_period"], unit["days_total"], unit["level"]) == ("2024-05-01", 2, 7, "정보")
    assert unit["type_label"] == "2025년 상반기 단위 불일치 구간 보정"
    assert "MISSING_ROW-SB-PV01-2024-05-13" not in items
    assert doc["checks"]["alerts"]["by_level"] == {"확인 요청": 2, "정보": 1}
    assert doc["checks"]["low_efficiency"]["facility_days"] == 1
    assert "원인은 제공 데이터에서 확인할 수 없습니다" in doc["summary_sentences"][2]


def test_external_alert_rejected():
    with pytest.raises(ValueError):
        AlertSnapshot("monitoring", "L", None, "r", (AlertDay("X", "SOURCE_MISMATCH", "BR-PV01", date(2024, 5, 6)),))


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음")
@pytest.mark.parametrize("start", ["2023-11-06", "2024-03-04", "2024-11-18", "2025-06-30", "2025-12-29", "2026-08-24"])
def test_real_data_weeks_pass_schema(start):
    """실제 제공 데이터: 경계 주(첫 주·일사 시작·부분 관측·단위 보정 끝·연말·마지막 주)가 계약을 통과한다. 값은 보지 않는다."""
    doc = build_report_body("weekly", start, alerts=EMPTY)
    assert schema_errors(doc) == []
