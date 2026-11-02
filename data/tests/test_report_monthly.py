"""운영보고서 월간 본문 — 합성 제공 폴더(`report_month_dir`, 값은 모두 지어낸 값)로 규칙을 확인한다.

기대값은 테스트 안에서 합성 CSV 행으로 따로 계산한다. 실제 데이터는 계약 통과와 채점 도구 대조만 본다(값을 적지 않음).
"""

from __future__ import annotations

import copy
import csv
import importlib.util
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import jsonschema
import pytest

from watt_data.paths import find_data_dir
from watt_data.query import registry
from watt_data.query.frames import load_frames
from watt_data.report import AlertSnapshot, ReportCheckFailed, ReportRequestError, build_report_body
from watt_data.report.inputs import load_report_data
from watt_data.report.reconcile_monthly import aggregate_check_monthly

CONTRACT = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달/contract"
EMPTY = AlertSnapshot("monitoring", "TEST-LOAD", None, "test-rule", ())


def _checker():
    spec = importlib.util.spec_from_file_location("validate_examples", CONTRACT / "validate_examples.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.check


def contract_errors(doc) -> list[str]:
    schema = json.loads((CONTRACT / "report_body.schema.json").read_text(encoding="utf-8"))
    errors = [f"{list(e.path)}: {e.message}" for e in jsonschema.Draft202012Validator(schema).iter_errors(doc)]
    return errors or _checker()(doc)


def month(folder, ym, **kw):
    return build_report_body("monthly", f"{ym}-01", alerts=kw.pop("alerts", EMPTY), data_dir=folder, **kw)


def gen_sum(folder, ids, lo, hi) -> Decimal:
    path = next(Path(folder).glob("01_*.csv"))
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return sum(
            (Decimal(r["발전량_kWh"]) for r in csv.DictReader(handle) if r["설비ID"] in ids and lo <= r["일자"] <= hi),
            Decimal(0),
        )


def kwh(num) -> Decimal:
    return Decimal(str(num["value"])) * 1000


def kpi(doc, key):
    return next(k for k in doc["kpis"] if k["key"] == key)


@pytest.mark.parametrize("ym", ["2023-11", "2024-03", "2024-11", "2025-02", "2025-03", "2025-04", "2025-06"])
def test_contract_passes(report_month_dir, ym):
    assert contract_errors(month(report_month_dir, ym)) == []


def test_first_month_has_no_comparisons(report_month_dir):
    doc = month(report_month_dir, "2023-11")
    assert [c["available"] for c in doc["comparisons"]] == [False, False, False, False]
    assert doc["comparisons"][2]["reason"].startswith("연 누계 일부(2023-01-01~10-31)가 제공 데이터 기간")
    assert kpi(doc, "ytd_generation")["value"]["value"] is None
    sc = doc["settlement_change"]
    assert [r["key"] for r in sc["rows"]] == ["current", "prev_month"] and sc["ratios"]["settlement"][
        "display"
    ] == "비교 불가"
    assert doc["summary_sentences"][0].endswith("전월이 제공 데이터 기간(2023-11-01~) 밖이라 비교하지 않았습니다.")
    trend = doc["trend_13m"]
    assert len(trend) == 13 and [t["available"] for t in trend].count(True) == 1  # 2023-11만
    assert trend[0]["generation"]["display"] == "—"  # 0으로 잇지 않는다


def test_year_ago_not_available_before_data(report_month_dir):
    doc = month(report_month_dir, "2024-03")
    avail = {c["key"]: c["available"] for c in doc["comparisons"]}
    assert avail == {"prev_month": True, "prev_year_month": False, "ytd": True, "prev_year_ytd": False}
    yoy = kpi(doc, "generation")["compare"][2]
    assert (yoy["value"]["display"], yoy["change"]["display"]) == ("비교 불가", "비교 불가")
    assert "전년" not in doc["summary_sentences"][0]


def test_new_facility_uses_common_facilities(report_month_dir):
    """2025-03: BR-PV06이 03-15 첫 기록. 전월·전년 비교는 BR-PV01·SB-PV01만으로 이번·비교 기간을 다시 더한다."""
    doc = month(report_month_dir, "2025-03")
    assert doc["facilities"]["ids"] == ["BR-PV01", "BR-PV06", "SB-PV01"]
    common = ["BR-PV01", "SB-PV01"]
    cmp = {c["key"]: c for c in doc["comparisons"]}
    assert cmp["prev_month"]["common_facility_ids"] == common and cmp["ytd"]["common_facility_ids"] is None
    g = kpi(doc, "generation")["compare"]
    assert g[0]["facility_basis"] == "common"
    assert kwh(g[0]["current"]) == gen_sum(report_month_dir, common, "2025-03-01", "2025-03-31")
    assert kwh(g[0]["value"]) == gen_sum(report_month_dir, common, "2025-02-01", "2025-02-28")
    assert kwh(kpi(doc, "generation")["value"]) == gen_sum(
        report_month_dir, doc["facilities"]["ids"], "2025-03-01", "2025-03-31"
    )
    pv06 = next(f for f in doc["facility_table"] if f["facility_id"] == "BR-PV06")
    assert (pv06["days_expected"], pv06["change"]["display"]) == (17, "비교 불가")  # 첫 기록 전은 누락 아님
    hq = {h["hq"]: h for h in doc["hq_table"]}
    assert hq["보령"]["compare_facility_ids"] == ["BR-PV01"] and hq["신보령"]["compare_facility_ids"] is None
    assert sum(h["share"]["value"] for h in doc["hq_table"]) == pytest.approx(100)
    trend = doc["trend_13m"]
    assert (trend[-1]["facility_count"], trend[-1]["composition_changed"], trend[-2]["composition_changed"]) == (
        3,
        True,
        False,
    )
    assert doc["settlement_change"]["rows"][0]["label"] == "당월(2025.03, 공통 2기)"
    assert "공통 설비 2기 기준입니다(BR-PV06 제외)" in doc["footnotes"][-1]
    assert (
        "BR-PV06은 2025-03-15부터 기록이 있어 전월·전년 동월·전년 동일 누계 비교에서 뺐습니다"
        in doc["summary_sentences"][2]
    )
    codes = [c["code"] for c in doc["limits"]["caveats"]]
    assert {"SHORT_HISTORY_FACILITY", "ZERO_OR_MISSING_DAYS"} <= set(codes)
    assert doc["checks"]["missing_rows"]["items"] == [{"facility_id": "SB-PV01", "date": "2025-03-10"}]


def test_next_month_mixes_bases(report_month_dir):
    """2025-04: 전월(3월)에는 BR-PV06 기록이 있어 전체 비교, 전년 동월은 공통 2기."""
    doc = month(report_month_dir, "2025-04")
    cmp = {c["key"]: c["common_facility_ids"] for c in doc["comparisons"]}
    assert cmp["prev_month"] is None and cmp["prev_year_month"] == ["BR-PV01", "SB-PV01"]
    s1 = doc["summary_sentences"][0]
    assert "전월보다" in s1 and "전년 동월(공통 설비 2기 기준)보다" in s1
    labels = [r["label"] for r in doc["settlement_change"]["rows"]]
    assert labels == ["당월(2025.04)", "전월(2025.03)", "전년 동월(2024.04, 2기)"]
    assert "ZERO_OR_MISSING_DAYS" in [c["code"] for c in doc["limits"]["caveats"]]  # 추이에 3월이 들어간다
    change = doc["checks"]["capacity_changes"]
    assert change["count"] == 1 and change["items"][0]["facility_id"] == "BR-PV01"


def test_settlement_change_identity_and_units(report_month_dir):
    doc = month(report_month_dir, "2025-02")
    sc = doc["settlement_change"]
    r = {k: sc["ratios"][k]["value"] for k in ("settlement", "generation", "unit_price")}
    assert r["settlement"] == pytest.approx(r["generation"] * r["unit_price"], rel=1e-12)
    cur = sc["rows"][0]
    assert cur["unit_price"]["value"] == pytest.approx(cur["settlement"]["value"] / (cur["generation"]["value"] * 1000))
    assert sc["relation_text"].endswith("세 지표의 산술 관계이며, 원인별 기여율이 아닙니다.")
    money = kpi(doc, "settlement")["value"]
    assert money["display_unit"] == "만 원" and money["display"].count(".") == 1  # 만 원, 소수 1자리
    assert "추정 정산액(주간 SMP 기준 근사)은 약 " in doc["summary_sentences"][1]


def test_future_facility_not_in_earlier_month(report_month_dir):
    doc = month(report_month_dir, "2025-02")
    assert "BR-PV06" not in doc["facilities"]["ids"]
    assert "SHORT_HISTORY_FACILITY" not in [c["code"] for c in doc["limits"]["caveats"]]


def test_sections_and_period_rules(report_month_dir):
    assert month(report_month_dir, "2025-02")["sections"]["included"] == ["facility"]  # 기본값의 daily는 뺀다
    doc = month(report_month_dir, "2025-02", sections=["daily"])
    assert (doc["sections"]["included"], doc["sections"]["excluded"]) == ([], ["facility"])
    with pytest.raises(ReportRequestError) as err:
        build_report_body("monthly", "2025-02-02", alerts=EMPTY, data_dir=report_month_dir)
    assert err.value.code == "period_invalid"
    replay = AlertSnapshot("replay", None, 1, "r", ())
    with pytest.raises(ReportRequestError) as err:
        month(report_month_dir, "2025-02", alerts=replay, mode="replay", as_of="2025-02-28")  # 공개 상한 02-27
    assert err.value.code == "period_incomplete"


@pytest.mark.parametrize(
    ("path", "item"),
    [
        (("hq_table", 0, "generation"), "hq.보령"),
        (("trend_13m", 5, "settlement"), "trend.2024-07.settlement"),
        (("settlement_change", "rows", 1, "generation"), "settlement_change.prev_month.generation"),
    ],
)
def test_tampered_monthly_body_is_caught(report_month_dir, path, item):
    doc = copy.deepcopy(month(report_month_dir, "2025-02"))
    target = doc
    for key in path:
        target = target[key]
    target["value"] += 0.5
    data = load_report_data(report_month_dir).cut(date(2025, 2, 28))
    with pytest.raises(ReportCheckFailed) as err:
        aggregate_check_monthly(doc, data, expected_missing=0)
    assert err.value.detail["item"] == item


def _same_as_tools(doc, frames):
    args = {
        "facility_ids": doc["facilities"]["ids"],
        "start_date": doc["period"]["start"],
        "end_date": doc["period"]["end"],
    }
    tool = {
        name: next(v.value for v in registry.call(name, args, frames).values if v.label == label)
        for name, label in (
            ("get_generation", "기간 합계"),
            ("get_settlement", "기간 합계"),
            ("get_capacity_factor", "기간 평균 이용률"),
        )
    }
    assert kpi(doc, "generation")["value"]["value"] * 1000 == pytest.approx(tool["get_generation"], abs=1e-6)
    assert kpi(doc, "settlement")["value"]["value"] == pytest.approx(tool["get_settlement"], abs=0.01)
    assert kpi(doc, "capacity_factor")["value"]["value"] == pytest.approx(tool["get_capacity_factor"], abs=1e-9)


def test_same_numbers_as_grading_tools(report_month_dir):
    _same_as_tools(month(report_month_dir, "2025-03"), load_frames(report_month_dir))


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음")
def test_real_data_all_months_pass_contract_and_match_tools():
    """실제 제공 데이터 완결 월 전부가 검증 3단계·계약을 통과하고, 몇 달은 채점 도구와 같은 값을 낸다(값은 적지 않음)."""
    months = [
        f"{y}-{m:02d}"
        for y in (2023, 2024, 2025, 2026)
        for m in range(1, 13)
        if "2023-11" <= f"{y}-{m:02d}" <= "2026-08"
    ]
    frames = load_frames()
    for ym in months:
        doc = build_report_body("monthly", f"{ym}-01", alerts=EMPTY)
        assert contract_errors(doc) == [], ym
        if ym in ("2024-02", "2025-06", "2026-04"):
            _same_as_tools(doc, frames)
