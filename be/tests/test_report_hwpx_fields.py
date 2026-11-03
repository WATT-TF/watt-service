import copy
import json
from pathlib import Path

import pytest

from watt_be.report_hwpx_fields import TABLE_ROWS, Author, delta, hwpx_view

EXAMPLES = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달/contract/examples"


def example(name):  # 계약 예시(가짜 값). 기대값은 예시 본문에서 읽고 숫자를 고정하지 않는다
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def kpi(body, key):
    return next(k for k in body["kpis"] if k["key"] == key)


def compare(body, key, to):
    return next(c for c in kpi(body, key)["compare"] if c["to"] == to and c["basis"] == "total")


def test_delta_matches_pdf_marks():
    assert delta({"value": 4.1, "display": "+4.10", "display_unit": "%"}) == "▲ +4.10%"
    assert delta({"value": -2.66, "display": "−2.66", "display_unit": "%"}) == "▼ −2.66%"
    assert delta({"value": 0, "display": "0.00", "display_unit": "%p"}) == "– 0.00%p"
    assert delta({"value": None, "display": "—"}) == "—"


def test_monthly_fields_copy_display_strings():
    body = example("monthly_fake")
    f = hwpx_view(body, Author("담당자A", "데이터팀")).fields
    gen, settle = kpi(body, "generation"), kpi(body, "settlement")
    assert f["period"] == "2025년 4월" and f["tag"] == " [예시 · 가짜 값]"
    assert f["title_main"] == body["title"].split(" [")[0] and f["files"] == "01·03·04"
    assert f["summary"] == " ".join(body["summary_sentences"]) and f["headline"] == body["summary_sentences"][0]
    assert f["item_generation"].startswith(f"{gen['value']['display']} MWh (전월 대비 ▲ ")
    assert compare(body, "generation", "prev_year_month")["change"]["display"] in f["item_generation"]
    assert f["item_settlement"].startswith(f"{settle['value']['display']} 만 원 (전월 대비")
    assert (f["author"], f["team"]) == ("담당자A", "데이터팀")
    assert f["generated"] == "2026. 11. 2."
    assert f["relation"] == body["settlement_change"]["relation_text"]
    assert f["alerts"].startswith("확인 요청 1건 · 정보 6건.")
    assert body["sources"]["attribution"] in f["notes"]
    assert all(c["text"] in f["notes"] for c in body["limits"]["caveats"])


def test_table_rows_use_kpi_label_unit_and_compare_values():
    body = example("monthly_fake")
    f = hwpx_view(body, Author(None, None)).fields
    for i, (key, to) in enumerate(TABLE_ROWS, 1):
        k, c = kpi(body, key), compare(body, key, to)
        assert (f[f"r{i}_name"], f[f"r{i}_unit"]) == (k["label"], k["value"]["display_unit"])
        assert (f[f"r{i}_compare"], f[f"r{i}_current"]) == (c["value"]["display"], c["current"]["display"])
        assert f[f"r{i}_change"] == delta(c["change"])
    assert (f["author"], f["team"]) == ("[성명]", "[부서명]")  # 작성자 정보가 없으면 양식 빈칸 그대로


def test_common_facility_basis_is_marked():
    body = example("monthly_2026_composition_fake")
    view = hwpx_view(body, Author(None, None))
    f = view.fields
    assert f["r1_basis"] == "전월(공통)" and f["r5_basis"] == "전월"  # SMP 는 전체 기준
    assert f["r1_current"] == compare(body, "generation", "prev_month")["current"]["display"]  # 공통 설비 이번 값
    assert "▼ −2.66%(공통 설비 기준)" in f["item_generation"]
    assert f["tag"] == " [예시 · 가짜 값 · 설비 구성 변경]"
    assert view.bars[0].label == "월간 발전량 · 전월(공통)"


def test_unavailable_comparison_is_not_invented():
    body = copy.deepcopy(example("monthly_fake"))
    gen = kpi(body, "generation")
    gen["compare"] = [c for c in gen["compare"] if c["to"] != "prev_year_month"]
    period = next(p for p in body["comparisons"] if p["key"] == "prev_year_month")
    period.update(available=False, reason="전년 동월 자료가 제공 데이터 시작 전입니다.")
    view = hwpx_view(body, Author(None, None))
    f = view.fields
    assert (f["r2_compare"], f["r2_change"]) == ("—", "비교 불가")
    assert f["r2_current"] == gen["value"]["display"]
    assert "전년 동월 비교 불가" in f["item_generation"]
    assert "전년 동월: 전년 동월 자료가 제공 데이터 시작 전입니다." in f["notes"]
    assert (view.bars[1].value, view.bars[1].display) == (None, "비교 불가")


def test_null_compare_counts_as_unavailable_with_period_reason():
    body = copy.deepcopy(example("monthly_fake"))  # 첫 달 본문 모양: 비교 항목은 있고 값이 null
    reason = "전월이 제공 데이터 기간 밖이라 비교하지 않았습니다"
    for k in body["kpis"]:
        for c in k.get("compare") or []:
            if c["to"] == "prev_month":
                c["value"] = {
                    "value": None,
                    "unit": "MWh",
                    "display": "비교 불가",
                    "display_unit": None,
                    "reason": reason,
                }
                c["change"] = {
                    "value": None,
                    "unit": "%",
                    "display": "비교 불가",
                    "display_unit": None,
                    "reason": reason,
                }
    next(p for p in body["comparisons"] if p["key"] == "prev_month").update(available=False, reason=reason)
    f = hwpx_view(body, Author(None, None)).fields
    assert f["item_settlement"].endswith("(전월 비교 불가)")
    assert (f["r1_compare"], f["r1_change"]) == ("—", "비교 불가")
    assert f"전월: {reason}." in f["notes"] and f"{reason}. " not in f["notes"].replace(f"전월: {reason}. ", "")


@pytest.mark.parametrize("name", ["monthly_fake", "monthly_2026_composition_fake"])
def test_no_cause_wording_is_added(name):
    f = hwpx_view(example(name), Author(None, None)).fields
    added = {k: v for k, v in f.items() if k not in ("summary", "headline", "subline", "notes", "relation")}
    assert not any(word in v for v in added.values() for word in ("때문", "영향으로", "고장", "증설"))
    assert "원인은 판정하지 않으며" in f["alerts"]
