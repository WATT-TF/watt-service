import copy
import io
import json
import re
import zipfile
from pathlib import Path
from xml.dom import minidom

import pytest
from PIL import Image

from watt_be.report_export import UnsupportedReport
from watt_be.report_hwpx import CHART, SECTION, render_hwpx
from watt_be.report_hwpx_chart import DAILY_DISPLAY_H, DISPLAY_H, DISPLAY_W, DPI
from watt_be.report_hwpx_doc import TEXT_W
from watt_be.report_hwpx_fields import Author
from watt_data.paths import find_data_dir
from watt_data.report import AlertSnapshot, build_report_body

EXAMPLES = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달/contract/examples"
MONTHLY = ["monthly_fake", "monthly_2026_composition_fake"]
ALL = [*MONTHLY, "weekly_fake"]
PARTS = {
    "mimetype",
    "version.xml",
    "META-INF/manifest.xml",
    "META-INF/container.xml",
    "Contents/content.hpf",
    "Contents/header.xml",
    "Contents/section0.xml",
    "settings.xml",
}


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def unzip(data):
    return zipfile.ZipFile(io.BytesIO(data))


def first_month(body):
    """첫 달 본문 모양: 모든 비교 값이 null."""
    body = copy.deepcopy(body)
    for k in body["kpis"]:
        for c in k.get("compare") or []:
            c["value"] = {
                "value": None,
                "unit": "MWh",
                "display": "비교 불가",
                "display_unit": None,
                "reason": "기간 밖",
            }
            c["change"] = {
                "value": None,
                "unit": "%",
                "display": "비교 불가",
                "display_unit": None,
                "reason": "기간 밖",
            }
    return body


@pytest.mark.parametrize("name", ALL)
def test_render_is_valid_hwpx_package(name):
    z = unzip(render_hwpx(example(name), Author("담당자A", None)))
    first = z.infolist()[0]
    assert (first.filename, first.compress_type, z.read("mimetype")) == (
        "mimetype",
        zipfile.ZIP_STORED,
        b"application/hwp+zip",
    )
    assert set(z.namelist()) == PARTS | {CHART}
    for part in ("Contents/header.xml", SECTION, "Contents/content.hpf"):
        minidom.parseString(z.read(part))  # 이스케이프가 깨지면 여기서 실패
    assert 'id="chart" href="BinData/chart.png"' in z.read("Contents/content.hpf").decode()


@pytest.mark.parametrize("name", ALL)
def test_every_style_reference_exists_in_header(name):
    z = unzip(render_hwpx(example(name), Author(None, None)))
    head, sec = z.read("Contents/header.xml").decode(), z.read(SECTION).decode()
    for tag, ref in (("charPr", "charPrIDRef"), ("paraPr", "paraPrIDRef"), ("borderFill", "borderFillIDRef")):
        defined = set(re.findall(rf'<hh:{tag} id="(\d+)"', head))
        used = set(re.findall(rf'{ref}="(\d+)"', sec)) | set(re.findall(rf'{ref}="(\d+)"', head))
        used.discard("4294967295")  # 문단 번호 수준 8~10의 '없음'(받은 양식 그대로)
        assert used <= defined, (tag, used - defined)
    for group, tag in (("charProperties", "charPr"), ("paraProperties", "paraPr"), ("borderFills", "borderFill")):
        count = int(re.search(rf'<hh:{group} itemCnt="(\d+)"', head).group(1))
        assert count == len(re.findall(rf"<hh:{tag} id=", head))


@pytest.mark.parametrize("name", ALL)
def test_tables_fit_text_width_and_declared_shape(name):
    sec = minidom.parseString(unzip(render_hwpx(example(name), Author(None, None))).read(SECTION))
    tables = sec.getElementsByTagName("hp:tbl")
    assert len(tables) >= 4  # 결재란 · 제목 · 주요 지표 비교 · 설비별(· 알림)
    for t in tables:
        rows = [r for r in t.childNodes if r.nodeName == "hp:tr"]
        assert len(rows) == int(t.getAttribute("rowCnt"))
        width = int(t.getElementsByTagName("hp:sz")[0].getAttribute("width"))
        assert width <= TEXT_W
        for r in rows:
            cells = [c for c in r.childNodes if c.nodeName == "hp:tc"]
            assert len(cells) == int(t.getAttribute("colCnt"))
            sizes = [c.getElementsByTagName("hp:cellSz")[-1] for c in cells]
            assert sum(int(s.getAttribute("width")) for s in sizes) == width


@pytest.mark.parametrize("name", ALL)
def test_values_and_no_placeholder_brackets(name):
    body = example(name)
    xml = unzip(render_hwpx(body, Author("담당자A", None))).read(SECTION).decode("utf-8")
    gen = next(k for k in body["kpis"] if k["key"] == "generation")
    assert gen["value"]["display"] in xml and "담당자A" in xml
    assert all(s in xml for s in body["summary_sentences"])
    assert not re.search(r"\[(성명|부서명|수신자|문서번호|발신)", xml)  # 자료 없는 공문 칸은 만들지 않는다
    assert 'pageNum pos="BOTTOM_CENTER"' in xml


@pytest.mark.parametrize(("name", "height"), [("monthly_fake", DISPLAY_H), ("weekly_fake", DAILY_DISPLAY_H)])
def test_chart_picture_natural_size_equals_display_size(name, height):
    z = unzip(render_hwpx(example(name), Author(None, None)))
    img = Image.open(io.BytesIO(z.read(CHART)))
    assert round(img.info["dpi"][0]) == DPI
    assert (img.width * 7200 // DPI, img.height * 7200 // DPI) == (DISPLAY_W, height)
    pic = minidom.parseString(z.read(SECTION)).getElementsByTagName("hp:pic")[0]
    for tag in ("hp:orgSz", "hp:curSz", "hp:sz"):
        e = pic.getElementsByTagName(tag)[0]
        assert (int(e.getAttribute("width")), int(e.getAttribute("height"))) == (DISPLAY_W, height)


def test_first_month_has_no_empty_chart():
    z = unzip(render_hwpx(first_month(example("monthly_fake")), Author(None, None)))
    assert CHART not in z.namelist() and "<hp:pic" not in z.read(SECTION).decode()
    assert "BinData" not in z.read("Contents/content.hpf").decode()


def test_text_is_escaped():
    z = unzip(render_hwpx(example("monthly_fake"), Author("a < b & c", "팀")))
    xml = z.read(SECTION).decode()
    minidom.parseString(xml)
    assert "a &lt; b &amp; c" in xml


def test_same_body_gives_same_bytes():
    body = example("monthly_fake")
    assert render_hwpx(body, Author("x", None)) == render_hwpx(body, Author("x", None))


def test_other_kind_is_unsupported():
    body = example("weekly_fake") | {"kind": "scrap"}
    with pytest.raises(UnsupportedReport):
        render_hwpx(body, Author(None, None))


def weekly_xml(body):
    return unzip(render_hwpx(body, Author(None, None))).read(SECTION).decode("utf-8")


def test_weekly_has_daily_section_and_checks_without_relation():
    body = example("weekly_fake")
    xml = weekly_xml(body)
    for text in ("2025년 4월 14일~20일 태양광 주간 운영실적 보고", "□ 일별 실적", "&lt; 일별 발전량 (MWh) &gt;", "이번 주", "전주 대비",
                 "일사(MJ/㎡)", "SMP", body["smp"]["current"]["display"], body["checks"]["low_efficiency"]["label"]):  # fmt: skip
        assert text in xml, text
    for d in body["daily"]:
        assert d["generation"]["display"] in xml and d["prev_same_weekday"]["display"] in xml
    assert "정산액 관계" not in xml and "당월" not in xml


def test_weekly_without_weather_drops_weather_columns():
    body = copy.deepcopy(example("weekly_fake"))
    for d in body["daily"]:
        for k in ("irradiance", "precipitation"):
            d[k] = {"value": None, "unit": d[k]["unit"], "status": "not_provided", "display": "미제공"}
    xml = weekly_xml(body)
    assert "일사(MJ/㎡)" not in xml and "미제공" not in xml and "□ 일별 실적" in xml


def test_weekly_without_daily_section_has_no_daily_part_or_chart():
    body = copy.deepcopy(example("weekly_fake"))
    body["sections"]["included"].remove("daily")
    z = unzip(render_hwpx(body, Author(None, None)))
    assert "□ 일별 실적" not in z.read(SECTION).decode() and CHART not in z.namelist()


def test_weekly_title_across_months():
    body = copy.deepcopy(example("weekly_fake"))
    body["period"] |= {"start": "2025-09-29", "end": "2025-10-05"}
    assert "2025년 9월 29일~10월 5일 태양광 주간 운영실적 보고" in weekly_xml(body)


@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
@pytest.mark.parametrize("start", ["2023-11-06", "2025-04-14", "2026-08-24"])  # 첫 주(전주 없음)·기상 있음·기상 없음
def test_real_weekly_body_renders(start):
    body = build_report_body("weekly", start, alerts=AlertSnapshot("monitoring", "load-x", None, "rule-x", ()))
    z = unzip(render_hwpx(body, Author(None, None)))
    xml = z.read(SECTION).decode("utf-8")
    minidom.parseString(xml)
    assert body["summary_sentences"][0] in xml and "□ 일별 실적" in xml


@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
@pytest.mark.parametrize("start", ["2023-11-01", "2025-04-01", "2026-04-01"])  # 첫 달(비교 불가)·보통·설비 구성 변경
def test_real_monthly_body_renders(start):
    body = build_report_body("monthly", start, alerts=AlertSnapshot("monitoring", "load-x", None, "rule-x", ()))
    z = unzip(render_hwpx(body, Author(None, None)))
    xml = z.read(SECTION).decode("utf-8")
    minidom.parseString(xml)
    assert body["summary_sentences"][0] in xml
    assert (CHART in z.namelist()) == (start != "2023-11-01")  # 첫 달은 비교할 막대가 없어 그림 생략
