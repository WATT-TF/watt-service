import json
import re
from pathlib import Path

import pytest
from jinja2 import UndefinedError

from watt_be.report_export import UnsupportedReport, alert_rows, filename, render_html, render_pdf
from watt_data.paths import find_data_dir
from watt_data.report import AlertSnapshot, build_report_body

HANDOFF = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달"
TEMPLATES = Path(__file__).resolve().parents[1] / "src/watt_be/templates/report"


def example(name):  # 계약 예시(가짜 값)
    return json.loads((HANDOFF / "contract/examples" / f"{name}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["weekly_fake", "insufficient_weekly_fake"])
def test_weekly_renders_display_values_on_three_sheets(name):
    body = example(name)
    html = render_html(body)
    assert html.count('<section class="sheet">') == 3
    assert body["title"].split(" [")[0] in html  # 본 제목, 꼬리표는 따로
    assert all(k["value"]["display"] in html for k in body["kpis"])
    assert all(r["generation"]["display"] in html for r in body["daily"])
    records = body["checks"]["records"]
    assert f"{records['recorded']} / {records['expected']}" in html  # 화면 ②와 같은 기록 설비·일
    assert body["sources"]["attribution"] in html and body["review_box"]["title"] in html


@pytest.mark.parametrize(
    ("low_efficiency", "shown"),
    [
        ({"status": "not_applied", "label": "효율 저하일 탐지(원인 미확인): 미적용 · 기상 자료 없음", "facility_days": None},
         "미적용 · 기상 자료 없음"),
        ({"status": "applied", "label": "효율 저하일 탐지(원인 미확인): 적용 · 판정 12설비·일", "facility_days": 0},
         "적용 · 판정 12설비·일"),
    ],
)  # fmt: skip
def test_low_efficiency_shows_data_label_not_fixed_text(low_efficiency, shown):
    """미적용 사유는 데이터(기상 없음·비교일 부족)일 수 있어 고정 문구("기능 적용 전")를 쓰지 않는다."""
    body = example("weekly_fake")
    body["checks"]["low_efficiency"] = low_efficiency
    html = render_html(body)
    assert shown in html and "기능 적용 전" not in html


def test_text_is_escaped():
    body = example("weekly_fake")
    body["summary_sentences"][0] = "<script>alert(1)</script>"
    html = render_html(body)
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_missing_field_is_an_error_not_a_blank():
    body = example("weekly_fake")
    del body["smp"]
    with pytest.raises(UndefinedError):
        render_html(body)


def test_unknown_kind_is_unsupported():
    body = example("weekly_fake") | {"kind": "quarterly"}
    with pytest.raises(UnsupportedReport):
        render_html(body)


@pytest.mark.parametrize("name", ["monthly_fake", "monthly_2026_composition_fake"])
def test_monthly_renders_display_values_on_four_sheets(name):
    body = example(name)
    html = render_html(body)
    assert html.count('<section class="sheet">') == 4
    assert all(k["value"]["display"] in html for k in body["kpis"])
    assert all(r["generation"]["display"] in html and r["share"]["display"] in html for r in body["hq_table"])
    assert all(m["settlement"]["display"] in html for m in body["trend_13m"])  # 부록 C 13개월 표
    assert body["settlement_change"]["relation_text"] in html and body["review_box"]["title"] in html
    changed = [m["month"] for m in body["trend_13m"] if m["composition_changed"]]
    assert ("◆" in html) == bool(changed)  # 설비 구성이 바뀐 달 표시
    if any(r["compare_facility_ids"] for r in body["hq_table"]):
        assert "기준입니다" in html  # 본부별 전월 비교 설비가 다르면 주석


def test_monthly_unavailable_comparison_shows_reason():
    body = example("monthly_fake")
    first = body["comparisons"][0]
    body["comparisons"][0] = first | {"available": False, "reason": "합성 사유: 비교 기간이 자료 밖"}
    assert "합성 사유: 비교 기간이 자료 밖" in render_html(body)


def test_alert_rows_group_info_by_type_and_period():
    body = example("weekly_fake")
    rows = alert_rows(body)
    levels = [r["level"] for r in rows]
    assert levels == sorted(levels, key=lambda lv: lv != "확인 요청")  # 확인 요청 먼저
    info = [r for r in rows if r["level"] == "정보"]
    items = [a for a in body["checks"]["alerts"]["items"] if a["level"] == "정보"]
    assert len(info) <= len(items) and sum(r["facilities"].count("·") + 1 for r in info) == len(items)


def test_filename():
    assert filename(example("weekly_fake"), "pdf") == "운영보고서_주간_2025-04-14.pdf"


def test_style_copies_match_design():
    tokens = (HANDOFF / "design/report_tokens.css").read_text(encoding="utf-8")
    assert (TEMPLATES / "tokens.css").read_text(encoding="utf-8") == tokens


def test_chart_font_follows_tokens():  # SVG 글자는 바깥 CSS를 받지 않아 속성으로 같은 글꼴 순서를 준다
    tokens = (TEMPLATES / "tokens.css").read_text(encoding="utf-8")
    families = re.search(r"--rpt-font: ([^;]+);", tokens).group(1)
    expected = ", ".join(f.strip().strip('"') for f in families.split(","))
    assert f'font-family="{expected}"' in render_html(example("weekly_fake"))


def test_pdf_has_three_a4_pages():
    weasyprint = pytest.importorskip("weasyprint")
    html = render_html(example("weekly_fake"))
    try:
        pages = weasyprint.HTML(string=html).render().pages
    except OSError as exc:  # pango 같은 시스템 라이브러리가 없는 환경(be 이미지에는 있다)
        pytest.skip(f"WeasyPrint 렌더링 불가: {exc}")
    assert len(pages) == 3
    assert render_pdf(html).startswith(b"%PDF-")


@pytest.mark.parametrize("name", ["monthly_fake", "monthly_2026_composition_fake"])
def test_monthly_pdf_has_four_a4_pages(name):
    weasyprint = pytest.importorskip("weasyprint")
    try:
        pages = weasyprint.HTML(string=render_html(example(name))).render().pages
    except OSError as exc:
        pytest.skip(f"WeasyPrint 렌더링 불가: {exc}")
    assert len(pages) == 4


@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
@pytest.mark.parametrize("start", ["2023-11-01", "2025-04-01", "2026-04-01"])  # 첫 달(비교 불가)·보통·설비 구성 변경
def test_real_monthly_body_fits_four_pages(start):
    weasyprint = pytest.importorskip("weasyprint")
    body = build_report_body("monthly", start, alerts=AlertSnapshot("monitoring", "load-x", None, "rule-x", ()))
    try:
        pages = weasyprint.HTML(string=render_html(body)).render().pages
    except OSError as exc:
        pytest.skip(f"WeasyPrint 렌더링 불가: {exc}")
    assert len(pages) == 4
