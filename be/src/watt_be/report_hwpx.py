"""운영보고서 한글(HWPX) 출력: 저장된 월간 본문 → 공문형 양식(templates/report/monthly_gongmun.hwpx)에 글자와 그림을 채운다.

- 양식은 2026-11-03 받은 '공문형_월간보고_양식.hwpx'에서 빈칸 글자만 {{칸 이름}}으로 바꾼 것이다. 문단·글자 모양·표는 그대로다.
- 채우기: Contents/section0.xml 의 <hp:t> 안 {{이름}} → 글자(XML 이스케이프), BinData/chart.png → 새 그림.
  값이 없는 칸이 있으면 멈춘다(PDF 템플릿의 StrictUndefined 와 같은 뜻). 줄 배치 정보가 없는 양식이라 한글이 열 때 다시 배치한다.
- zip: mimetype 을 맨 앞에 압축 없이 둔다(HWPX/OCF 규칙). 나머지 항목은 양식의 순서·압축 방식을 그대로 쓴다.
- 양식이 월간용이라 주간은 UnsupportedReport(라우터 501).
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Mapping
from functools import lru_cache
from importlib.resources import files
from typing import Any
from xml.sax.saxutils import escape

from .report_export import UnsupportedReport
from .report_hwpx_chart import bar_chart_png
from .report_hwpx_fields import Author, hwpx_view

TEMPLATE_VERSION = "report-hwpx-0.1"  # 양식·칸 구성 판
MEDIA_TYPE = "application/hwp+zip"
SECTION, CHART = "Contents/section0.xml", "BinData/chart.png"
TOKEN = re.compile(r"\{\{(\w+)\}\}")
KINDS = ("monthly",)


@lru_cache(maxsize=1)
def template() -> bytes:
    return files("watt_be").joinpath("templates/report/monthly_gongmun.hwpx").read_bytes()


def template_tokens(data: bytes) -> set[str]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return set(TOKEN.findall(z.read(SECTION).decode("utf-8")))


def _fill_xml(xml: str, fields: Mapping[str, str]) -> str:
    missing = sorted(set(TOKEN.findall(xml)) - set(fields))
    if missing:
        raise ValueError(f"양식 칸 값 없음: {missing}")
    return TOKEN.sub(lambda m: escape(fields[m.group(1)]), xml)


def fill(data: bytes, fields: Mapping[str, str], chart_png: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        infos = sorted(src.infolist(), key=lambda i: i.filename != "mimetype")  # mimetype 맨 앞
        for info in infos:
            content = src.read(info)
            if info.filename == SECTION:
                content = _fill_xml(content.decode("utf-8"), fields).encode("utf-8")
            elif info.filename == CHART:
                content = chart_png
            kind = zipfile.ZIP_STORED if info.filename == "mimetype" else info.compress_type
            dst.writestr(info, content, compress_type=kind)
    return out.getvalue()


def render_hwpx(body: Mapping[str, Any], author: Author) -> bytes:
    if body["kind"] not in KINDS:
        raise UnsupportedReport(body["kind"])
    view = hwpx_view(body, author)
    return fill(template(), view.fields, bar_chart_png(view.bars))
