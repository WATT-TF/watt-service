"""한글(HWPX · OWPML) 모양 정의: 글꼴·글자·문단·테두리 모양과 그 XML, 받은 양식에서 그대로 쓰는 고정 부품.

report_hwpx_doc.Doc 가 쓴 모양을 모아 이 함수들로 header.xml 을 만든다. 단위 HWPUNIT: 1pt = 100, 1mm ≈ 283.5.
"""

from __future__ import annotations

from dataclasses import dataclass
from xml.sax.saxutils import quoteattr

FONTS = (("맑은 고딕", "FCAT_GOTHIC"), ("HY헤드라인M", "FCAT_GOTHIC"))  # 한글·윈도우 기본 글꼴
LANGS = ("HANGUL", "LATIN", "HANJA", "JAPANESE", "OTHER", "SYMBOL", "USER")
NS = (
    'xmlns:ha="http://www.hancom.co.kr/hwpml/2011/app" xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" '
    'xmlns:hp10="http://www.hancom.co.kr/hwpml/2016/paragraph" xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
    'xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core" xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head" '
    'xmlns:hhs="http://www.hancom.co.kr/hwpml/2011/history" xmlns:hm="http://www.hancom.co.kr/hwpml/2011/master-page" '
    'xmlns:hpf="http://www.hancom.co.kr/schema/2011/hpf" xmlns:dc="http://purl.org/dc/elements/1.1/" '
    'xmlns:opf="http://www.idpf.org/2007/opf/" xmlns:ooxmlchart="http://www.hancom.co.kr/hwpml/2016/ooxmlchart" '
    'xmlns:hwpunitchar="http://www.hancom.co.kr/hwpml/2016/HwpUnitChar" xmlns:epub="http://www.idpf.org/2007/ops" '
    'xmlns:config="urn:oasis:names:tc:opendocument:xmlns:config:1.0"'
)


@dataclass(frozen=True)
class Char:
    """글자 모양. font = FONTS 순번, size = pt."""

    font: int = 0
    size: float = 10
    color: str = "#000000"
    bold: bool = False


@dataclass(frozen=True)
class Para:
    """문단 모양. indent 가 음수면 내어쓰기(둘째 줄부터 left + |indent| 에서 시작)."""

    align: str = "JUSTIFY"  # LEFT · RIGHT · CENTER · JUSTIFY
    line: int = 160  # 줄 간격 %
    left: int = 0
    indent: int = 0
    prev: int = 0  # 문단 위 간격
    next: int = 0  # 문단 아래 간격
    keep_next: bool = False  # 다음 문단과 같은 쪽에


Line = tuple[str, str]  # (굵기 "0.12 mm", 색)


@dataclass(frozen=True)
class Border:
    """칸 테두리·배경. 선이 None 이면 그리지 않는다."""

    top: Line | None = None
    bottom: Line | None = None
    left: Line | None = None
    right: Line | None = None
    fill: str | None = None


def fontfaces_xml() -> str:
    """7개 언어 모두 같은 글꼴 목록(FONTS 순번 = 글자 모양 font)."""
    return (
        f'<hh:fontfaces itemCnt="{len(LANGS)}">'
        + "".join(
            f'<hh:fontface lang="{lang}" fontCnt="{len(FONTS)}">'
            + "".join(
                f'<hh:font id="{i}" face={quoteattr(face)} type="TTF" isEmbedded="0"><hh:typeInfo familyType="{family}" '
                'weight="6" proportion="0" contrast="0" strokeVariation="1" armStyle="1" letterform="1" midline="1" xHeight="1"/>'
                "</hh:font>"
                for i, (face, family) in enumerate(FONTS)
            )
            + "</hh:fontface>"
            for lang in LANGS
        )
        + "</hh:fontfaces>"
    )


def _all(value: object) -> str:
    return " ".join(f'{lang.lower()}="{value}"' for lang in LANGS)


def char_xml(i: int, c: Char) -> str:
    return (
        f'<hh:charPr id="{i}" height="{round(c.size * 100)}" textColor="{c.color}" shadeColor="none" useFontSpace="0" '
        f'useKerning="0" symMark="NONE" borderFillIDRef="1"><hh:fontRef {_all(c.font)}/><hh:ratio {_all(100)}/>'
        f"<hh:spacing {_all(0)}/><hh:relSz {_all(100)}/><hh:offset {_all(0)}/>{'<hh:bold/>' if c.bold else ''}</hh:charPr>"
    )


def para_xml(i: int, p: Para) -> str:
    margin = "".join(
        f'<hc:{k} value="{v}" unit="HWPUNIT"/>'
        for k, v in (("intent", p.indent), ("left", p.left), ("right", 0), ("prev", p.prev), ("next", p.next))
    )
    return (
        f'<hh:paraPr id="{i}" tabPrIDRef="0" condense="0" fontLineHeight="0" snapToGrid="0" suppressLineNumbers="0" checked="0">'
        f'<hh:align horizontal="{p.align}" vertical="BASELINE"/><hh:heading type="NONE" idRef="0" level="0"/>'
        '<hh:breakSetting breakLatinWord="KEEP_WORD" breakNonLatinWord="KEEP_WORD" widowOrphan="0" '
        f'keepWithNext="{int(p.keep_next)}" keepLines="0" pageBreakBefore="0" lineWrap="BREAK"/>'
        f'<hh:autoSpacing eAsianEng="0" eAsianNum="0"/><hh:margin>{margin}</hh:margin>'
        f'<hh:lineSpacing type="PERCENT" value="{p.line}" unit="HWPUNIT"/>'
        '<hh:border borderFillIDRef="1" offsetLeft="0" offsetRight="0" offsetTop="0" offsetBottom="0" connect="0" ignoreMargin="0"/>'
        "</hh:paraPr>"
    )


def border_xml(i: int, b: Border) -> str:
    def side(tag: str, line: Line | None) -> str:
        width, color = line or ("0.1 mm", "#000000")
        return f'<hh:{tag} type="{"SOLID" if line else "NONE"}" width="{width}" color="{color}"/>'

    fill = (f'<hc:fillBrush><hc:winBrush faceColor="{b.fill}" hatchColor="#999999" alpha="0"/></hc:fillBrush>'
            if b.fill else "")  # fmt: skip
    return (
        f'<hh:borderFill id="{i}" threeD="0" shadow="0" centerLine="NONE" breakCellSeparateLine="0">'
        '<hh:slash type="NONE" Crooked="0" isCounter="0"/><hh:backSlash type="NONE" Crooked="0" isCounter="0"/>'
        f"{side('leftBorder', b.left)}{side('rightBorder', b.right)}{side('topBorder', b.top)}{side('bottomBorder', b.bottom)}"
        f'<hh:diagonal type="SOLID" width="0.1 mm" color="#000000"/>{fill}</hh:borderFill>'
    )


# 받은 양식 그대로(탭·문단 번호). 스타일 목록은 이름만 그대로 두고 모두 바탕글 모양(문단 0·글자 0)을 가리킨다
TAB_PROPERTIES = (
    '<hh:tabProperties itemCnt="3"><hh:tabPr id="0" autoTabLeft="0" autoTabRight="0"/>'
    '<hh:tabPr id="1" autoTabLeft="1" autoTabRight="0"/><hh:tabPr id="2" autoTabLeft="0" autoTabRight="1"/></hh:tabProperties>'
)
NUMBERINGS = (
    '<hh:numberings itemCnt="1"><hh:numbering id="1" start="0">'
    + "".join(
        f'<hh:paraHead start="1" level="{lv}" align="LEFT" useInstWidth="{int(lv <= 4)}" autoIndent="1" widthAdjust="0" '
        f'textOffsetType="PERCENT" textOffset="50" numFormat="{fmt}" charPrIDRef="{ref}" checkable="0"'
        + (f">{text}</hh:paraHead>" if text else "/>")
        for lv, fmt, ref, text in (
            (1, "DIGIT", 0, "^1."),
            (2, "HANGUL_SYLLABLE", 0, "^2."),
            (3, "DIGIT", 0, "^3)"),
            (4, "HANGUL_SYLLABLE", 0, "^4)"),
            (5, "DIGIT", 0, ""),
            (6, "DIGIT", 0, ""),
            (7, "DIGIT", 0, ""),
            (8, "DIGIT", 4294967295, ""),
            (9, "DIGIT", 4294967295, ""),
            (10, "DIGIT", 4294967295, ""),
        )  # fmt: skip
    )
    + "</hh:numbering></hh:numberings>"
)
STYLES = (
    '<hh:styles itemCnt="14">'
    + "".join(
        f'<hh:style id="{i}" type="PARA" name="{name}" engName="{eng}" paraPrIDRef="0" charPrIDRef="0" '
        f'nextStyleIDRef="{i}" langID="1042" lockForm="0"/>'
        for i, (name, eng) in enumerate(
            (
                ("바탕글", "Normal"),
                ("본문", "Body"),
                *((f"개요 {n}", f"Outline {n}") for n in range(1, 8)),
                ("쪽 번호", "Page Number"),
                ("머리말", "Header"),
                ("각주", "Footnote"),
                ("미주", "Endnote"),
                ("메모", "Memo"),
            )
        )  # fmt: skip
    )
    + "</hh:styles>"
)
VERSION = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?><hv:HCFVersion xmlns:hv="http://www.hancom.co.kr/hwpml/2011/version" '
    'tagetApplication="WORDPROCESSOR" major="5" minor="0" micro="5" buildNumber="0" xmlVersion="1.4" '
    'application="watt-be" appVersion="report-hwpx"/>'
)
SETTINGS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?><ha:HWPApplicationSetting '
    'xmlns:ha="http://www.hancom.co.kr/hwpml/2011/app" xmlns:config="urn:oasis:names:tc:opendocument:xmlns:config:1.0">'
    '<ha:CaretPosition listIDRef="0" paraIDRef="0" pos="0"/></ha:HWPApplicationSetting>'
)
CONTAINER = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?><ocf:container '
    'xmlns:ocf="urn:oasis:names:tc:opendocument:xmlns:container" xmlns:hpf="http://www.hancom.co.kr/schema/2011/hpf">'
    '<ocf:rootfiles><ocf:rootfile full-path="Contents/content.hpf" media-type="application/hwpml-package+xml"/>'
    "</ocf:rootfiles></ocf:container>"
)
MANIFEST = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>'
    '<odf:manifest xmlns:odf="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"/>'
)
