import copy
import json
from pathlib import Path

import pytest

from watt_be.report_hwpx_fields import TABLE_ROWS, Author, delta, hwpx_view
from watt_be.report_hwpx_weekly import weekly_view

EXAMPLES = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달/contract/examples"


def example(name):  # 계약 예시(가짜 값). 기대값은 예시 본문에서 읽고 숫자를 고정하지 않는다
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def kpi(body, key):
    return next(k for k in body["kpis"] if k["key"] == key)


def compare(body, key, to):
    return next(c for c in kpi(body, key)["compare"] if c["to"] == to and c["basis"] == "total")


def all_text(view):
    rows = [*view.compare_rows, *(view.facility_rows or ()), *view.alert_rows]
    return " ".join(
        [view.title, view.tag or "", view.meta, view.alerts_line, view.relation, *view.summary, *view.notes]
        + [t for _, t in view.overview]
        + [c for r in rows for c in r.cells]
        + [b.label for b in view.bars]
    )


def test_delta_matches_pdf_marks():
    assert delta({"value": 4.1, "display": "+4.10", "display_unit": "%"}) == "▲ +4.10%"
    assert delta({"value": -2.66, "display": "−2.66", "display_unit": "%"}) == "▼ −2.66%"
    assert delta({"value": 0, "display": "0.00", "display_unit": "%p"}) == "– 0.00%p"
    assert delta({"value": None, "display": "—"}) == "—"


def test_monthly_view_copies_display_strings():
    body = example("monthly_fake")
    v = hwpx_view(body, Author("담당자A", "데이터팀"))
    assert (v.title, v.tag) == ("2025년 4월 태양광 운영실적 보고", "예시 · 가짜 값")
    assert v.meta == "2026. 11. 2. · 작성 담당자A(데이터팀)"
    assert dict(v.overview) == {
        "대상": f"보령 4기 · 신보령 2기, 총 {body['facilities']['label']}",
        "기간": "2025-04-01 ~ 2025-04-30 (30일)",
        "자료": f"제공 데이터 01·03·04, 자료 기준일 {body['basis']['data_until']}",
    }
    assert v.summary == tuple(body["summary_sentences"])
    assert v.relation == body["settlement_change"]["relation_text"]
    assert v.alerts_line == "확인 요청 1건 · 정보 6건. 원인은 판정하지 않습니다."
    assert body["sources"]["attribution"] in v.notes
    assert all(c["text"] in v.notes for c in body["limits"]["caveats"])
    assert "출처: 제공 데이터 01 발전량·용량·이용률(단위 보정 완료), 03 " in " ".join(v.notes)


def test_meta_without_author_has_no_blank_brackets():
    v = hwpx_view(example("monthly_fake"), Author(None, None))
    assert v.meta == "2026. 11. 2."
    assert "[" not in all_text(v).replace(f"[{v.tag}]", "")


def test_compare_rows_use_kpi_label_unit_and_compare_values():
    body = example("monthly_fake")
    rows = hwpx_view(body, Author(None, None)).compare_rows
    for row, (key, to, _) in zip(rows, TABLE_ROWS, strict=True):
        k, c = kpi(body, key), compare(body, key, to)
        assert row.cells[0] == f"{k['label']} ({k['value']['display_unit']})"
        assert row.cells[2:] == (c["value"]["display"], c["current"]["display"], delta(c["change"]))
        assert row.trend == c["change"]["value"]


def test_common_facility_basis_is_marked():
    body = example("monthly_2026_composition_fake")
    v = hwpx_view(body, Author(None, None))
    assert v.compare_rows[0].cells[1] == "전월(공통)" and v.compare_rows[4].cells[1] == "전월"  # SMP 는 전체 기준
    assert (
        v.compare_rows[0].cells[3] == compare(body, "generation", "prev_month")["current"]["display"]
    )  # 공통 설비 당월
    assert v.compare_rows[1].cells[4] == "▼ −2.66%"
    assert v.tag == "예시 · 가짜 값 · 설비 구성 변경"
    assert v.bars[0].label == "월간 발전량 · 전월(공통)"


def test_unavailable_comparison_is_not_invented():
    body = copy.deepcopy(example("monthly_fake"))
    gen = kpi(body, "generation")
    gen["compare"] = [c for c in gen["compare"] if c["to"] != "prev_year_month"]
    period = next(p for p in body["comparisons"] if p["key"] == "prev_year_month")
    period.update(available=False, reason="전년 동월 자료가 제공 데이터 시작 전입니다.")
    v = hwpx_view(body, Author(None, None))
    assert v.compare_rows[1].cells[2:] == ("—", gen["value"]["display"], "비교 불가")
    assert v.compare_rows[1].trend is None
    assert "전년 동월: 전년 동월 자료가 제공 데이터 시작 전입니다." in v.notes
    assert (v.bars[1].value, v.bars[1].display) == (None, "비교 불가")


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
    v = hwpx_view(body, Author(None, None))
    assert v.compare_rows[0].cells[2:] == ("—", kpi(body, "generation")["value"]["display"], "비교 불가")
    assert v.notes.count(f"전월: {reason}.") == 1


def test_facility_rows_follow_sections():
    body = example("monthly_2026_composition_fake")
    rows = hwpx_view(body, Author(None, None)).facility_rows
    assert [r.cells[0] for r in rows] == [r["facility_id"] for r in body["facility_table"]]
    new = next(r for r in rows if r.cells[0] == "BR-PV06")
    assert (new.cells[-1], new.trend) == ("—", None)  # 전월 기록이 없는 설비
    body = copy.deepcopy(body)
    body["sections"]["included"] = []
    assert hwpx_view(body, Author(None, None)).facility_rows is None


def test_alert_rows_are_grouped_like_pdf():
    v = hwpx_view(example("monthly_fake"), Author(None, None))
    assert v.alert_rows[0].cells == ("확인 요청", "발전량 행 누락", "BR-PV03", "2025-04-17")
    assert v.alert_rows[1].cells[0] == "정보" and v.alert_rows[1].cells[2].startswith("BR-PV01, BR-PV03, ")
    assert v.alert_rows[1].cells[3] == "2025-01-01 ~ 2025-06-30"


@pytest.mark.parametrize("name", ["monthly_fake", "monthly_2026_composition_fake"])
def test_no_cause_wording_is_added(name):
    v = hwpx_view(example(name), Author(None, None))
    copied = {*v.summary, *v.notes, v.relation}  # 본문 문장 그대로 옮긴 것은 빼고 본다
    added = all_text(v)
    for text in copied:
        added = added.replace(text, "")
    assert not any(word in added for word in ("때문", "영향으로", "고장", "증설"))
    assert "원인은 판정하지 않습니다" in v.alerts_line


def test_weekly_compare_rows_use_prev_week_with_daily_mean_basis():
    body = example("weekly_fake")
    v = weekly_view(body, Author(None, None))
    daily_mean = next(k for k in body["kpis"] if k["key"] == "daily_mean_generation")
    (c,) = daily_mean["compare"]
    assert c["basis"] == "daily_mean"
    assert v.compare_rows[1].cells == (
        f"{daily_mean['label']} ({daily_mean['value']['display_unit']})",
        "전주",
        c["value"]["display"],
        c["current"]["display"],
        delta(c["change"]),
    )


def test_weekly_smp_line_copies_values_without_change():
    body = example("weekly_fake")
    smp = body["smp"]
    line = weekly_view(body, Author(None, None)).smp
    assert line.startswith(
        f"이번 주 {smp['current']['display']} 원/kWh, 전주 {smp['compare'][0]['value']['display']} 원/kWh"
    )
    assert "%" not in line.split("(")[0]  # 본문에 증감 값이 없어 만들지 않는다


def test_weekly_checks_copy_counts_and_low_days():
    body = example("weekly_fake")
    checks = dict(weekly_view(body, Author(None, None)).checks)
    c = body["checks"]
    assert f"{c['records']['recorded']} / {c['records']['expected']} 설비·일" in checks["기록"]
    assert all(x["generation"]["display"] in checks["발전량 낮은 일자"] for x in c["low_days"])
    assert checks[None] == c["low_efficiency"]["label"]
