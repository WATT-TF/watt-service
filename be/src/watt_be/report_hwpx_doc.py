"""한글(HWPX · OWPML) 문서 쓰기: 모양 목록(header.xml)과 본문(section0.xml)을 코드로 만들고 zip 으로 묶는다.

- 글꼴·글자·문단·테두리 모양과 고정 부품은 report_hwpx_style.
- 요소 모양(구역 설정·표·그림·탭·문단 번호·스타일 목록)은 11/03 받은 공문형 양식(hwpxlib 출력)을 따른다.
  글꼴·글자·문단·테두리 모양은 이 보고서용으로 새로 정했다(양식은 모든 글자가 옛 HFT 글꼴 한양견고딕이고 표에 선이 없었다).
- 글자·문단·테두리 모양은 쓰는 대로 모아 번호를 매긴다(같은 모양은 한 번만). 글자 0번·문단 0번 = 바탕글.
- 줄 배치 정보(linesegarray)는 넣지 않는다. 한글이 열 때 다시 배치한다.
- 그림은 원래 크기 = 표시 크기로 넣는다(PNG 해상도를 맞춰 잘림·늘어남이 없게). 단위 HWPUNIT: 1pt = 100, 1mm ≈ 283.5.
"""

from __future__ import annotations

import io
import itertools
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from xml.sax.saxutils import escape, quoteattr

from .report_hwpx_style import (
    CONTAINER,
    MANIFEST,
    NS,
    NUMBERINGS,
    SETTINGS,
    STYLES,
    TAB_PROPERTIES,
    VERSION,
    Border,
    Char,
    Para,
    border_xml,
    char_xml,
    fontfaces_xml,
    para_xml,
)

MIMETYPE = b"application/hwp+zip"
_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
PAGE_W, PAGE_H = 59528, 84188  # A4
MARGIN_X, MARGIN_TOP, MARGIN_BOTTOM, HEADER, FOOTER = 5669, 4252, 4252, 2835, 2835  # 20·15·15·10·10 mm
TEXT_W = PAGE_W - 2 * MARGIN_X  # 본문 너비 48190 (170 mm)
BASE_CHAR = Char()  # 바탕글 글자(0번)
CELL_PAD_X, CELL_PAD_Y = 340, 141  # 칸 안 여백 1.2 mm · 0.5 mm


@dataclass(frozen=True)
class Cell:
    paras: tuple[str, ...]  # Doc.para() 로 만든 문단 XML
    border: Border = Border()


class Doc:
    """문단을 차례로 쌓고, 쓴 모양을 모아 header.xml 을 만든다."""

    def __init__(self) -> None:
        self.chars: dict[Char, int] = {Char(): 0}
        self.paras: dict[Para, int] = {Para(): 0}
        self.borders: dict[Border, int] = {Border(): 1}  # 1번 = 선 없음(글자·문단·쪽·표 바깥)
        self.body: list[str] = []
        self._ids = itertools.count(1)

    def _id(self, table: dict, key) -> int:
        start = 1 if table is self.borders else 0
        return table.setdefault(key, len(table) + start)

    # ── 본문 조각 ──────────────────────────────────────────────
    def run(self, text: str, char: Char) -> str:
        return f'<hp:run charPrIDRef="{self._id(self.chars, char)}"><hp:t>{escape(text)}</hp:t></hp:run>'

    def obj(self, xml: str, char: Char = BASE_CHAR) -> str:
        """표·그림 하나를 글자처럼 넣는 run."""
        return f'<hp:run charPrIDRef="{self._id(self.chars, char)}">{xml}<hp:t/></hp:run>'

    def para(self, para: Para, *runs: str, page_break: bool = False) -> str:
        inner = "".join(runs) or '<hp:run charPrIDRef="0"><hp:t/></hp:run>'
        return (f'<hp:p id="{next(self._ids)}" paraPrIDRef="{self._id(self.paras, para)}" styleIDRef="0" '
                f'pageBreak="{int(page_break)}" columnBreak="0" merged="0">{inner}</hp:p>')  # fmt: skip

    def add(self, para: Para, *runs: str, page_break: bool = False) -> None:
        self.body.append(self.para(para, *runs, page_break=page_break))

    def table(self, rows: Sequence[Sequence[Cell]], widths: Sequence[int], heights: Sequence[int],
              header_rows: int = 0) -> str:  # fmt: skip
        """칸 합치기 없는 표. 머리 줄(header_rows)은 쪽이 넘어가면 되풀이한다."""
        if any(len(r) != len(widths) for r in rows) or len(rows) != len(heights):
            raise ValueError("표 칸 수가 맞지 않음")
        none = self.borders[Border()]
        out = [
            f'<hp:tbl id="{next(self._ids)}" zOrder="0" numberingType="TABLE" textWrap="TOP_AND_BOTTOM" '
            f'textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" pageBreak="CELL" repeatHeader="{int(header_rows > 0)}" '
            f'rowCnt="{len(rows)}" colCnt="{len(widths)}" cellSpacing="0" borderFillIDRef="{none}" noAdjust="0">'
            f'<hp:sz width="{sum(widths)}" widthRelTo="ABSOLUTE" height="{sum(heights)}" heightRelTo="ABSOLUTE" protect="0"/>'
            '<hp:pos treatAsChar="1" affectLSpacing="0" flowWithText="1" allowOverlap="0" holdAnchorAndSO="0" '
            'vertRelTo="PARA" horzRelTo="COLUMN" vertAlign="TOP" horzAlign="LEFT" vertOffset="0" horzOffset="0"/>'
            '<hp:outMargin left="0" right="0" top="0" bottom="0"/>'
            f'<hp:inMargin left="{CELL_PAD_X}" right="{CELL_PAD_X}" top="{CELL_PAD_Y}" bottom="{CELL_PAD_Y}"/>'
        ]
        for r, (row, h) in enumerate(zip(rows, heights, strict=True)):
            out.append("<hp:tr>")
            for c, (cell, w) in enumerate(zip(row, widths, strict=True)):
                out.append(
                    f'<hp:tc name="" header="{int(r < header_rows)}" hasMargin="0" protect="0" editable="1" dirty="0" '
                    f'borderFillIDRef="{self._id(self.borders, cell.border)}">'
                    '<hp:subList id="" textDirection="HORIZONTAL" lineWrap="BREAK" vertAlign="CENTER" linkListIDRef="0" '
                    'linkListNextIDRef="0" textWidth="0" textHeight="0" hasTextRef="0" hasNumRef="0">'
                    f"{''.join(cell.paras) or self.para(Para())}</hp:subList>"
                    f'<hp:cellAddr colAddr="{c}" rowAddr="{r}"/><hp:cellSpan colSpan="1" rowSpan="1"/>'
                    f'<hp:cellSz width="{w}" height="{h}"/>'
                    f'<hp:cellMargin left="{CELL_PAD_X}" right="{CELL_PAD_X}" top="{CELL_PAD_Y}" bottom="{CELL_PAD_Y}"/></hp:tc>'
                )
            out.append("</hp:tr>")
        out.append("</hp:tbl>")
        return "".join(out)

    def picture(self, item_id: str, width: int, height: int) -> str:
        """BinData 그림(content.hpf 항목 id). 원래 크기 = 표시 크기 = 잘라 낼 범위."""
        w, h = width, height
        return (
            f'<hp:pic id="{next(self._ids)}" zOrder="1" numberingType="PICTURE" textWrap="TOP_AND_BOTTOM" '
            f'textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" href="" groupLevel="0" instid="{next(self._ids)}" reverse="0">'
            f'<hp:offset x="0" y="0"/><hp:orgSz width="{w}" height="{h}"/><hp:curSz width="{w}" height="{h}"/>'
            f'<hp:flip horizontal="0" vertical="0"/><hp:rotationInfo angle="0" centerX="{w // 2}" centerY="{h // 2}" rotateimage="1"/>'
            '<hp:renderingInfo><hc:transMatrix e1="1" e2="0" e3="0" e4="0" e5="1" e6="0"/>'
            '<hc:scaMatrix e1="1" e2="0" e3="0" e4="0" e5="1" e6="0"/><hc:rotMatrix e1="1" e2="0" e3="0" e4="0" e5="1" e6="0"/>'
            "</hp:renderingInfo>"
            '<hp:lineShape color="#000000" width="0" style="NONE" endCap="FLAT" headStyle="NORMAL" tailStyle="NORMAL" '
            'headfill="1" tailfill="1" headSz="MEDIUM_MEDIUM" tailSz="MEDIUM_MEDIUM" outlineStyle="NORMAL" alpha="0"/>'
            f'<hp:imgRect><hc:pt0 x="0" y="0"/><hc:pt1 x="{w}" y="0"/><hc:pt2 x="{w}" y="{h}"/><hc:pt3 x="0" y="{h}"/></hp:imgRect>'
            f'<hp:imgClip left="0" right="{w}" top="0" bottom="{h}"/>'
            '<hp:inMargin left="0" right="0" top="0" bottom="0"/>'
            f'<hp:imgDim dimwidth="{w}" dimheight="{h}"/>'
            f'<hc:img binaryItemIDRef={quoteattr(item_id)} bright="0" contrast="0" effect="REAL_PIC" alpha="0"/>'
            f'<hp:sz width="{w}" widthRelTo="ABSOLUTE" height="{h}" heightRelTo="ABSOLUTE" protect="0"/>'
            '<hp:pos treatAsChar="1" affectLSpacing="0" flowWithText="1" allowOverlap="0" holdAnchorAndSO="0" '
            'vertRelTo="PARA" horzRelTo="COLUMN" vertAlign="TOP" horzAlign="LEFT" vertOffset="0" horzOffset="0"/>'
            '<hp:outMargin left="0" right="0" top="0" bottom="0"/></hp:pic>'
        )

    def section_controls(self, page_number: Char) -> str:
        """첫 문단 맨 앞: 구역 설정(A4·여백) + 한 단 + 쪽 번호(아래 가운데 '- 1 -')."""
        none = self.borders[Border()]
        fills = "".join(
            f'<hp:pageBorderFill type="{t}" borderFillIDRef="{none}" textBorder="PAPER" headerInside="0" footerInside="0" '
            'fillArea="PAPER"><hp:offset left="1417" right="1417" top="1417" bottom="1417"/></hp:pageBorderFill>'
            for t in ("BOTH", "EVEN", "ODD")
        )
        note = ('<hp:autoNumFormat type="DIGIT" userChar="" prefixChar="" suffixChar=")" supscript="0"/>'
                '<hp:noteLine length="-1" type="SOLID" width="0.12 mm" color="#000000"/>')  # fmt: skip
        sec = (
            '<hp:secPr id="" textDirection="HORIZONTAL" spaceColumns="1134" tabStop="8000" tabStopVal="400" '
            'tabStopUnit="HWPUNIT" outlineShapeIDRef="1" memoShapeIDRef="0" textVerticalWidthHead="0" masterPageCnt="0">'
            '<hp:grid lineGrid="0" charGrid="0" wonggojiFormat="0"/>'
            '<hp:startNum pageStartsOn="BOTH" page="0" pic="0" tbl="0" equation="0"/>'
            '<hp:visibility hideFirstHeader="0" hideFirstFooter="0" hideFirstMasterPage="0" border="SHOW_ALL" '
            'fill="SHOW_ALL" hideFirstPageNum="0" hideFirstEmptyLine="0" showLineNumber="0"/>'
            '<hp:lineNumberShape restartType="0" countBy="0" distance="0" startNumber="0"/>'
            f'<hp:pagePr landscape="WIDELY" width="{PAGE_W}" height="{PAGE_H}" gutterType="LEFT_ONLY">'
            f'<hp:margin header="{HEADER}" footer="{FOOTER}" gutter="0" left="{MARGIN_X}" right="{MARGIN_X}" '
            f'top="{MARGIN_TOP}" bottom="{MARGIN_BOTTOM}"/></hp:pagePr>'
            f'<hp:footNotePr>{note}<hp:noteSpacing betweenNotes="283" belowLine="567" aboveLine="850"/>'
            '<hp:numbering type="CONTINUOUS" newNum="1"/><hp:placement place="EACH_COLUMN" beneathText="0"/></hp:footNotePr>'
            f'<hp:endNotePr>{note}<hp:noteSpacing betweenNotes="0" belowLine="567" aboveLine="850"/>'
            '<hp:numbering type="CONTINUOUS" newNum="1"/><hp:placement place="END_OF_DOCUMENT" beneathText="0"/></hp:endNotePr>'
            f"{fills}</hp:secPr>"
        )
        return (f'<hp:run charPrIDRef="{self._id(self.chars, page_number)}">{sec}'
                '<hp:ctrl><hp:colPr id="" type="NEWSPAPER" layout="LEFT" colCount="1" sameSz="1" sameGap="0"/></hp:ctrl>'
                '<hp:ctrl><hp:pageNum pos="BOTTOM_CENTER" formatType="DIGIT" sideChar="-"/></hp:ctrl></hp:run>')  # fmt: skip

    # ── 파일 ──────────────────────────────────────────────────
    def section_xml(self) -> str:
        return f"<?xml version='1.0' encoding='utf-8'?><hs:sec {NS}>{''.join(self.body)}</hs:sec>"

    def header_xml(self) -> str:
        borders = "".join(border_xml(i, b) for b, i in self.borders.items())
        chars = "".join(char_xml(i, c) for c, i in self.chars.items())
        paras = "".join(para_xml(i, p) for p, i in self.paras.items())
        return (
            f"<?xml version='1.0' encoding='utf-8'?><hh:head {NS} version=\"1.4\" secCnt=\"1\">"
            '<hh:beginNum page="1" footnote="1" endnote="1" pic="1" tbl="1" equation="1"/><hh:refList>'
            f"{fontfaces_xml()}"
            f'<hh:borderFills itemCnt="{len(self.borders)}">{borders}</hh:borderFills>'
            f'<hh:charProperties itemCnt="{len(self.chars)}">{chars}</hh:charProperties>'
            f"{TAB_PROPERTIES}{NUMBERINGS}"
            f'<hh:paraProperties itemCnt="{len(self.paras)}">{paras}</hh:paraProperties>'
            f"{STYLES}</hh:refList>"
            '<hh:compatibleDocument targetProgram="HWP201X"><hh:layoutCompatibility/></hh:compatibleDocument>'
            '<hh:docOption><hh:linkinfo path="" pageInherit="1" footnoteInherit="0"/></hh:docOption>'
            '<hh:trackchageConfig flags="56"/></hh:head>'
        )

    def package(self, title: str, images: Iterable[tuple[str, bytes]]) -> bytes:
        """mimetype 을 맨 앞에 압축 없이(HWPX/OCF 규칙), 나머지는 deflate."""
        images = list(images)
        items = "".join(
            f'<opf:item id={quoteattr(i)} href="BinData/{i}.png" media-type="image/png" isEmbeded="1"/>'
            for i, _ in images
        )
        hpf = (
            f'<?xml version=\'1.0\' encoding=\'utf-8\'?><opf:package {NS} version="" unique-identifier="" id="">'
            f"<opf:metadata><opf:title>{escape(title)}</opf:title><opf:language>ko</opf:language></opf:metadata>"
            '<opf:manifest><opf:item id="header" href="Contents/header.xml" media-type="application/xml"/>'
            '<opf:item id="section0" href="Contents/section0.xml" media-type="application/xml"/>'
            f'<opf:item id="settings" href="settings.xml" media-type="application/xml"/>{items}</opf:manifest>'
            '<opf:spine><opf:itemref idref="header"/><opf:itemref idref="section0"/></opf:spine></opf:package>'
        )
        parts: list[tuple[str, bytes]] = [
            ("version.xml", VERSION.encode()),
            ("META-INF/manifest.xml", MANIFEST.encode()),
            ("META-INF/container.xml", CONTAINER.encode()),
            ("Contents/content.hpf", hpf.encode()),
            ("Contents/header.xml", self.header_xml().encode()),
            ("Contents/section0.xml", self.section_xml().encode()),
            ("settings.xml", SETTINGS.encode()),
            *((f"BinData/{i}.png", data) for i, data in images),
        ]
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:  # 날짜를 고정해 같은 본문이면 같은 파일
            z.writestr(zipfile.ZipInfo("mimetype", _ZIP_TIME), MIMETYPE, compress_type=zipfile.ZIP_STORED)
            for name, data in parts:
                z.writestr(zipfile.ZipInfo(name, _ZIP_TIME), data, compress_type=zipfile.ZIP_DEFLATED)
        return out.getvalue()
