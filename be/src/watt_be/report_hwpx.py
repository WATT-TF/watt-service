"""운영보고서 한글(HWPX) 출력: 저장된 월간·주간 본문 → 개조식 보고서(A4).

- 월간 차례: 결재란 → 제목 상자 → 작성일·작성자 → □ 개요 → □ 주요 실적(요약 문장·주요 지표 비교 표·증감률 그림)
  (비교할 수 있는 막대가 없으면 그림 생략) → □ 설비별 실적(본문 sections 에 있을 때) → □ 확인사항(알림 표·정산액 관계) → ※ 참고. 쪽 번호는 아래 가운데.
- 주간 차례: 같은 머리 → □ 개요 → □ 주요 실적(요약 문장·전주 대비 표·SMP 한 줄) → □ 일별 실적(그림·표) → □ 설비별 실적
  → □ 확인사항(알림 표·기록·발전량 낮은 일자·효율 저하일) → ※ 참고. 정산액 관계 문장은 주간 본문에 없어 쓰지 않는다.
- 글꼴: 제목·□ 큰 제목 HY헤드라인M, 나머지 맑은 고딕. 표는 위아래 굵은 선·안쪽 가는 선, 머리 줄 배경색.
- 값은 report_hwpx_fields(본문 display 그대로), 문서 모양은 report_hwpx_doc. 받은 공문형 양식의 수신자·문서번호 등
  자료가 없는 칸은 만들지 않는다(11/03 '[ ] 빈칸이 그대로 나와 쓸 수 없다'는 검토 반영).
- 월간·주간 밖의 본문 종류는 UnsupportedReport(라우터 501).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .report_export import UnsupportedReport
from .report_hwpx_chart import DAILY_DISPLAY_H, DISPLAY_H, DISPLAY_W, bar_chart_png, daily_chart_png
from .report_hwpx_doc import TEXT_W, Cell, Doc
from .report_hwpx_fields import COMMON_NOTE, FACILITY_NOTE, Author, HwpxView, Row, hwpx_view
from .report_hwpx_style import Border, Char, Para
from .report_hwpx_weekly import WeeklyView, weekly_view

TEMPLATE_VERSION = "report-hwpx-0.3"  # 문서 구성 판(0.1 = 받은 공문형 양식 채우기, 0.3 = 주간 추가)
MEDIA_TYPE = "application/hwp+zip"
SECTION, CHART = "Contents/section0.xml", "BinData/chart.png"
KINDS = ("monthly", "weekly")

NAVY, GRAY, NOTE_INK = "#1B3A5C", "#595959", "#404040"
UP, DOWN = "#C8423A", "#2F62B8"  # 증가 빨강 · 감소 파랑(그림과 같음)
HEAD_FILL, TITLE_FILL = "#E9EEF4", "#F3F6FA"
BOLD, DARK, THIN = ("0.4 mm", NAVY), ("0.12 mm", "#404040"), ("0.12 mm", "#A6A6A6")

# 글자 모양(글꼴 0 = 맑은 고딕, 1 = HY헤드라인M)
C_TITLE = Char(1, 20, NAVY)
C_TAG, C_META, C_PAGE = Char(0, 10.5, GRAY), Char(0, 10, GRAY), Char(0, 9, GRAY)
C_H1 = Char(1, 15)
C_BODY, C_LABEL = Char(0, 12), Char(0, 12, bold=True)
C_CAPTION = Char(0, 11, bold=True)
C_TH, C_TD = Char(0, 10, bold=True), Char(0, 10)
C_NOTE, C_NOTE_HEAD = Char(0, 9, NOTE_INK), Char(0, 10, NOTE_INK, bold=True)

# 문단 모양
P_RIGHT = Para("RIGHT", 130)
P_TITLE_BOX = Para("CENTER", 130, prev=500)
P_TITLE = Para("CENTER", 125)
P_META = Para("RIGHT", 130, prev=300)
P_H1 = Para("LEFT", 130, prev=1300, next=400, keep_next=True)
P_ITEM = Para("JUSTIFY", 150, left=900, indent=-1550, next=250)  # ○ 다음 글자에 둘째 줄을 맞춘다
P_CAPTION = Para("CENTER", 130, prev=600, next=250, keep_next=True)
P_TABLE = Para("CENTER", 100)
P_TABLE_IN_ITEM = Para("CENTER", 100, prev=100, next=350)  # ○ 항목 사이에 끼운 표
P_TNOTE = Para("LEFT", 135, prev=250)
P_NOTE_HEAD = Para("LEFT", 130, prev=1400, next=250, keep_next=True)
P_NOTE = Para("LEFT", 135, left=200, indent=-650, next=100)
CELL = {"l": Para("LEFT", 125), "c": Para("CENTER", 125), "r": Para("RIGHT", 125)}


def _grid_border(r: int, c: int, rows: int, cols: int) -> Border:
    """위아래 굵은 선 · 머리 줄 아래 진한 선 · 안쪽 가는 선 · 왼쪽 오른쪽 바깥 선 없음."""
    return Border(
        top=BOLD if r == 0 else DARK if r == 1 else THIN,
        bottom=BOLD if r == rows - 1 else DARK if r == 0 else THIN,
        left=None if c == 0 else THIN,
        right=None if c == cols - 1 else THIN,
        fill=HEAD_FILL if r == 0 else None,
    )


def _trend_char(trend: float | None) -> Char:
    return Char(0, 10, UP) if trend and trend > 0 else Char(0, 10, DOWN) if trend and trend < 0 else C_TD


def _data_table(doc: Doc, head: Sequence[str], rows: Sequence[Row], widths: Sequence[int], align: str,
                trend_col: int | None = None) -> str:  # fmt: skip
    """머리 줄 + 본문 줄. align = 열별 'l'·'c'·'r'. trend_col 칸은 증감 부호에 따라 빨강·파랑."""
    n = len(rows) + 1
    out = [
        [Cell((doc.para(CELL["c"], doc.run(h, C_TH)),), _grid_border(0, c, n, len(head))) for c, h in enumerate(head)]
    ]
    for r, row in enumerate(rows, 1):
        cells = []
        for c, text in enumerate(row.cells):
            char = _trend_char(row.trend) if c == trend_col else C_TD
            cells.append(Cell((doc.para(CELL[align[c]], doc.run(text, char)),), _grid_border(r, c, n, len(head))))
        out.append(cells)
    return doc.table(out, widths, [1500] + [1400] * len(rows), header_rows=1)


def _sign_box(doc: Doc) -> str:
    """결재란(담당·검토·승인). 서명 칸은 비워 둔다."""
    line = ("0.12 mm", "#404040")
    th = Border(line, line, line, line, "#F2F2F2")
    td = Border(line, line, line, line)
    head = [Cell((doc.para(CELL["c"], doc.run(t, Char(0, 9.5, bold=True))),), th) for t in ("담당", "검토", "승인")]
    return doc.table([head, [Cell((), td)] * 3], [4300] * 3, [1000, 2300])


def _title_box(doc: Doc, v: HwpxView | WeeklyView) -> str:
    paras = [doc.para(P_TITLE, doc.run(v.title, C_TITLE))]
    if v.tag:
        paras.append(doc.para(P_TITLE, doc.run(f"[{v.tag}]", C_TAG)))
    border = Border(top=("0.7 mm", NAVY), bottom=("0.25 mm", NAVY), fill=TITLE_FILL)
    return doc.table([[Cell(tuple(paras), border)]], [TEXT_W], [3600 if v.tag else 3000])


def _item(doc: Doc, text: str, label: str | None = None) -> None:
    runs = [doc.run("○ ", C_BODY)]
    if label:
        runs.append(doc.run(f"{label}  ", C_LABEL))
    doc.add(P_ITEM, *runs, doc.run(text, C_BODY))


def has_chart(v: HwpxView) -> bool:
    """비교할 수 있는 막대가 하나도 없으면(첫 달 등) 그림을 넣지 않는다."""
    return any(bar.value is not None for bar in v.bars)


def _head(doc: Doc, v: HwpxView | WeeklyView) -> None:
    """결재란 · 제목 상자 · 작성일·작성자 · □ 개요."""
    doc.add(P_RIGHT, doc.section_controls(C_PAGE), doc.obj(_sign_box(doc)))
    doc.add(P_TITLE_BOX, doc.obj(_title_box(doc, v)))
    doc.add(P_META, doc.run(v.meta, C_META))
    doc.add(P_H1, doc.run("□ 개요", C_H1))
    for label, text in v.overview:
        _item(doc, text, label)


def _compare_table(doc: Doc, rows: Sequence[Row], current: str) -> None:
    """< 주요 지표 비교 > 표. current = 이번 기간 칸 이름(당월 · 이번 주)."""
    doc.add(P_CAPTION, doc.run("< 주요 지표 비교 >", C_CAPTION))
    head = ("지표 (단위)", "비교 기준", "비교값", current, "증감")
    doc.add(P_TABLE, doc.obj(_data_table(doc, head, rows, (16100, 10300, 6900, 6900, 7990), "lcrrr", 4)))
    if any("(공통)" in row.cells[1] for row in rows):
        doc.add(P_TNOTE, doc.run(f"※ {COMMON_NOTE}", C_NOTE))


def _facility_table(doc: Doc, rows: Sequence[Row] | None, change: str) -> None:
    """□ 설비별 실적(본문 sections 에 있을 때). change = 증감 칸 이름(전월 대비 · 전주 대비)."""
    if rows is None:
        return
    doc.add(P_H1, doc.run("□ 설비별 실적", C_H1))
    head = ("설비", "설비명", "용량(kW)", "발전량(MWh)", "평균 이용률(%)", "기록일수", change)
    widths = (4800, 11900, 5200, 7200, 7800, 4990, 6300)  # 맑은 고딕 10pt 실측 + 여유 2 mm
    doc.add(P_TABLE, doc.obj(_data_table(doc, head, rows, widths, "llrrrcr", 6)))
    doc.add(P_TNOTE, doc.run(f"※ {FACILITY_NOTE}", C_NOTE))


def _alerts(doc: Doc, line: str, rows: Sequence[Row]) -> None:
    doc.add(P_H1, doc.run("□ 확인사항", C_H1))
    _item(doc, line, "알림")
    if rows:
        head = ("구분", "알림", "설비", "기간")
        doc.add(P_TABLE_IN_ITEM, doc.obj(_data_table(doc, head, rows, (5400, 14000, 15890, 12900), "clcc")))


def _notes(doc: Doc, notes: Sequence[str]) -> Doc:
    doc.add(P_NOTE_HEAD, doc.run("※ 참고", C_NOTE_HEAD))
    for note in notes:
        doc.add(P_NOTE, doc.run(f"- {note}", C_NOTE))
    return doc


def build(v: HwpxView) -> Doc:
    doc = Doc()
    _head(doc, v)

    doc.add(P_H1, doc.run("□ 주요 실적", C_H1))
    for sentence in v.summary:
        _item(doc, sentence)
    _compare_table(doc, v.compare_rows, "당월")
    if has_chart(v):
        doc.add(P_CAPTION, doc.run("< 주요 지표 증감률 >", C_CAPTION))
        doc.add(P_TABLE, doc.obj(doc.picture("chart", DISPLAY_W, DISPLAY_H)))

    _facility_table(doc, v.facility_rows, "전월 대비")
    _alerts(doc, v.alerts_line, v.alert_rows)
    _item(doc, v.relation, "정산액 관계")
    return _notes(doc, v.notes)


def has_daily_chart(v: WeeklyView) -> bool:
    """그릴 막대가 하나도 없으면(모든 날 기록·비교 없음) 그림을 넣지 않는다."""
    return any(day.current is not None or day.prev is not None for day in v.days)


def build_weekly(v: WeeklyView) -> Doc:
    doc = Doc()
    _head(doc, v)

    doc.add(P_H1, doc.run("□ 주요 실적", C_H1))
    for sentence in v.summary:
        _item(doc, sentence)
    _compare_table(doc, v.compare_rows, "이번 주")
    _item(doc, v.smp, "SMP")

    if v.daily_rows is not None:
        doc.add(P_H1, doc.run("□ 일별 실적", C_H1))
        if has_daily_chart(v):
            doc.add(P_CAPTION, doc.run("< 일별 발전량 (MWh) >", C_CAPTION))
            doc.add(P_TABLE, doc.obj(doc.picture("chart", DISPLAY_W, DAILY_DISPLAY_H)))
        head = ("날짜", "발전량(MWh)", "전주 같은 요일(MWh)", "기록 설비")
        if v.weather:
            head += ("일사(MJ/㎡)", "강수(mm)")
            widths, align = (7600, 8400, 11000, 6800, 7600, 6790), "crrcrr"
        else:
            widths, align = (10000, 11000, 15190, 12000), "crrc"
        doc.add(P_CAPTION, doc.run("< 일별 상세 >", C_CAPTION))
        doc.add(P_TABLE, doc.obj(_data_table(doc, head, v.daily_rows, widths, align)))

    _facility_table(doc, v.facility_rows, "전주 대비")
    _alerts(doc, v.alerts_line, v.alert_rows)
    for label, text in v.checks:
        _item(doc, text, label)
    return _notes(doc, v.notes)


def render_hwpx(body: Mapping[str, Any], author: Author) -> bytes:
    if body["kind"] not in KINDS:
        raise UnsupportedReport(body["kind"])
    if body["kind"] == "weekly":
        week = weekly_view(body, author)
        images = [("chart", daily_chart_png(week.days))] if has_daily_chart(week) else []
        return build_weekly(week).package(body["title"], images)
    view = hwpx_view(body, author)
    images = [("chart", bar_chart_png(view.bars))] if has_chart(view) else []
    return build(view).package(body["title"], images)
