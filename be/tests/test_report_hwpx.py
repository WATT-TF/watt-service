import io
import json
import zipfile
from pathlib import Path
from xml.dom import minidom

import pytest

from watt_be.report_export import UnsupportedReport
from watt_be.report_hwpx import CHART, SECTION, fill, render_hwpx, template, template_tokens
from watt_be.report_hwpx_fields import Author, hwpx_view
from watt_data.paths import find_data_dir
from watt_data.report import AlertSnapshot, build_report_body

EXAMPLES = Path(__file__).resolve().parents[2] / "docs/guides/운영보고서_BE전달/contract/examples"


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def unzip(data):
    return zipfile.ZipFile(io.BytesIO(data))


@pytest.mark.parametrize("name", ["monthly_fake", "monthly_2026_composition_fake"])
def test_view_fills_exactly_the_template_blanks(name):
    assert set(hwpx_view(example(name), Author(None, None)).fields) == template_tokens(template())


@pytest.mark.parametrize("name", ["monthly_fake", "monthly_2026_composition_fake"])
def test_render_is_valid_hwpx_with_values_and_new_chart(name):
    body = example(name)
    z = unzip(render_hwpx(body, Author("담당자A", None)))
    first = z.infolist()[0]
    assert (first.filename, first.compress_type, z.read("mimetype")) == (
        "mimetype",
        zipfile.ZIP_STORED,
        b"application/hwp+zip",
    )
    assert sorted(z.namelist()) == sorted(unzip(template()).namelist())
    xml = z.read(SECTION).decode("utf-8")
    minidom.parseString(xml)  # 이스케이프가 깨지면 여기서 실패
    assert "{{" not in xml
    gen = next(k for k in body["kpis"] if k["key"] == "generation")
    assert gen["value"]["display"] in xml and "담당자A" in xml and "[부서명]" in xml
    assert "[수신자 또는 수신 부서]" in xml  # 자료가 없는 공문 머리는 양식 빈칸 그대로
    assert z.read(CHART).startswith(b"\x89PNG") and z.read(CHART) != unzip(template()).read(CHART)


def test_weekly_is_unsupported():
    with pytest.raises(UnsupportedReport):
        render_hwpx(example("weekly_fake"), Author(None, None))


def test_fill_escapes_and_refuses_missing_blank():
    fields = dict.fromkeys(template_tokens(template()), "a < b & c")
    xml = unzip(fill(template(), fields, b"\x89PNG")).read(SECTION).decode("utf-8")
    assert "a &lt; b &amp; c" in xml
    fields.pop("period")
    with pytest.raises(ValueError, match="period"):
        fill(template(), fields, b"\x89PNG")


@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
@pytest.mark.parametrize("start", ["2023-11-01", "2025-04-01", "2026-04-01"])  # 첫 달(비교 불가)·보통·설비 구성 변경
def test_real_monthly_body_fills_template(start):
    body = build_report_body("monthly", start, alerts=AlertSnapshot("monitoring", "load-x", None, "rule-x", ()))
    xml = unzip(render_hwpx(body, Author(None, None))).read(SECTION).decode("utf-8")
    minidom.parseString(xml)
    assert "{{" not in xml and body["summary_sentences"][0] in xml
