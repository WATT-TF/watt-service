import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from jinja2 import UndefinedError

from watt_be.report_export import UnsupportedReport, alert_rows, filename, render_html, render_pdf
from watt_be.report_hwpx_fields import Author
from watt_data.paths import find_data_dir
from watt_data.report import AlertSnapshot, build_report_body

HANDOFF = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달"
TEMPLATES = Path(__file__).resolve().parents[1] / "src/watt_be/templates/report"


def example(name):  # 계약 예시(가짜 값)
    return json.loads((HANDOFF / "contract/examples" / f"{name}.json").read_text(encoding="utf-8"))


def headings(html):
    return re.findall(r'<h2 class="sec[^"]*">([^<]+)</h2>', html)


@pytest.mark.parametrize("name", ["weekly_fake", "insufficient_weekly_fake"])
def test_weekly_renders_display_values(name):
    body = example(name)
    html = render_html(body)
    assert body["title"].split(" [")[0] in html  # 본 제목, 꼬리표는 따로
    name_part, period_part = body["title"].split(" [")[0].split(" — ")
    assert f"<h1>{name_part}</h1>" in html and period_part in html  # 제목 상자: 이름 / 기간 두 줄
    assert headings(html) == ["개요", "주요 실적", "일별 실적", "설비별 실적", "확인사항", "한계·유의사항", "근거·출처",
                              body["review_box"]["title"]]  # fmt: skip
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
def test_monthly_renders_display_values(name):
    body = example(name)
    html = render_html(body)
    assert html.count('<section class="sheet">') == 2  # 본문 · 부록(부록은 새 쪽에서 시작)
    start = body["period"]["start"]
    assert f"<h1>{start[:4]}년 {int(start[5:7])}월 태양광 운영실적 보고</h1>" in html  # 한글 보고서와 같은 제목
    assert headings(html)[:5] == ["개요", "주요 실적", "전월·전년 비교", "본부별 실적", "추정 정산액 변화"]
    assert all(k["value"]["display"] in html for k in body["kpis"])
    compares = [c for k in body["kpis"] for c in k.get("compare") or [] if c["value"]["value"] is not None]
    assert all(
        c["value"]["display"] in html and c["change"]["display"] in html for c in compares
    )  # 비교 표 = KPI 비교 전부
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
    html = render_html(body)
    assert html.count(f"{first['label']}: 합성 사유: 비교 기간이 자료 밖") == 1  # 칸은 '비교 불가', 사유는 ※ 로 한 번
    assert '<td class="c">비교 불가</td>' in html


def test_author_line_follows_hwpx():
    body = example("monthly_fake")
    y, m, d = body["basis"]["generated_at"][:10].split("-")
    date = f"{y}. {int(m)}. {int(d)}."
    assert f'<div class="docmeta">{date} · 작성 합성 작성자(합성팀)</div>' in render_html(
        body, Author("합성 작성자", "합성팀")
    )
    assert f'<div class="docmeta">{date}</div>' in render_html(body)  # 작성자를 모르면 날짜만


def test_sign_box_and_colored_deltas():
    html = render_html(example("monthly_fake"))
    assert "<th>담당</th><th>검토</th><th>승인</th>" in html  # 결재란(인쇄용 빈칸)
    assert '<span class="up">▲' in html or '<span class="down">▼' in html  # 증감 색(빨강·파랑)


def test_change_chart_only_when_something_compares():
    body = example("monthly_fake")
    assert "&lt; 주요 지표 증감률 &gt;" in render_html(body)
    for k in body["kpis"]:
        k["compare"] = []
    assert "&lt; 주요 지표 증감률 &gt;" not in render_html(body)  # 첫 달처럼 비교할 막대가 없으면 그림을 빼 둔다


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


def _pages(html):
    """WeasyPrint 쪽 수. pango 같은 시스템 라이브러리가 없는 환경이면 건너뛴다(be 이미지에는 있다)."""
    weasyprint = pytest.importorskip("weasyprint")
    try:
        return len(weasyprint.HTML(string=html).render().pages)
    except OSError as exc:
        pytest.skip(f"WeasyPrint 렌더링 불가: {exc}")


def _server_font() -> bool:
    """쪽 수는 be 이미지 글꼴(Pretendard GOV, be/Dockerfile) 기준이다. 글꼴이 없는 개발 PC·CI 는 나눔고딕 등으로 대체돼
    글자 폭이 달라 한 쪽이 더 나올 수 있으므로 쪽 수 확인을 건너뛴다(렌더링 자체는 확인한다)."""
    fc = shutil.which("fc-list")
    if fc is None:
        return False
    out = subprocess.run([fc, ":family=Pretendard GOV", "family"], capture_output=True, text=True, check=False).stdout
    return "Pretendard GOV" in out


def _expect_pages(html, n):
    pages = _pages(html)
    assert pages >= 1
    if not _server_font():
        pytest.skip(f"Pretendard GOV 없음: 쪽 수({pages}쪽)는 be 이미지 글꼴 기준으로만 본다")
    assert pages == n


def test_weekly_pdf_has_three_a4_pages():
    html = render_html(example("weekly_fake"))
    _expect_pages(html, 3)
    assert render_pdf(html).startswith(b"%PDF-")


@pytest.mark.parametrize("name", ["monthly_fake", "monthly_2026_composition_fake"])
def test_monthly_pdf_has_four_a4_pages(name):  # 본문 2쪽 + 부록 2쪽(본문은 이어 쓰고 부록은 새 쪽)
    _expect_pages(render_html(example(name), Author("합성 작성자", "합성팀")), 4)


@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
@pytest.mark.parametrize("start", ["2023-11-01", "2025-04-01", "2026-04-01"])  # 첫 달(비교 불가)·보통·설비 구성 변경
def test_real_monthly_body_fits_four_pages(start):
    body = build_report_body("monthly", start, alerts=AlertSnapshot("monitoring", "load-x", None, "rule-x", ()))
    _expect_pages(render_html(body), 4)
