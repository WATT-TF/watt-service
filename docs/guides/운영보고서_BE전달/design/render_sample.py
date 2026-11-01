"""A4 인쇄 시안: 본문 JSON(가짜 값) → HTML. be 템플릿(Jinja2 등)이 따라 할 구조를 보이는 참고용. 표준 라이브러리만.

규칙: 템플릿은 계산하지 않는다(표시 문자열 display 를 그대로 찍는다). 숫자 열은 오른쪽 정렬, 글자 9pt 이상,
상태는 색 + 아이콘 + 단어, 증감은 ▲▼ + 부호. 그래프의 막대 높이만 value 로 비례 계산한다.
사용: python3 -I render_sample.py <examples 폴더> <report_tokens.css> <출력 html>
"""

from __future__ import annotations

import json
import sys
from html import escape as e
from pathlib import Path

EX, TOKENS, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
PROJECT = "WATT? · 보령 태양광 근거형 질의응답 PoC"
ICON = {
    "warn": '<svg class="ic" viewBox="0 0 24 24"><path d="M12 3 2 21h20L12 3z" fill="none" stroke="currentColor" stroke-width="2"/>'
    '<path d="M12 10v5M12 18v.5" stroke="currentColor" stroke-width="2"/></svg>',
    "info": '<svg class="ic" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2"/>'
    '<path d="M12 11v6M12 7.5v.5" stroke="currentColor" stroke-width="2"/></svg>',
    "dash": '<svg class="ic" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2"/>'
    '<path d="M8 12h8" stroke="currentColor" stroke-width="2"/></svg>',
    "ok": '<svg class="ic" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2"/>'
    '<path d="m8 12 3 3 5-6" fill="none" stroke="currentColor" stroke-width="2"/></svg>',
}
STATUS = {
    "pass": ("ok", "info", "통과"),
    "fail": ("warn", "warn", "실패"),
    "not_applicable": ("dash", "neutral", "해당 없음"),
    "not_run": ("dash", "neutral", "미실행"),
}

CSS = """
@page { size: A4; margin: 14mm 13mm 16mm;
  @top-left { content: "PROJECT"; font: 9pt var(--rpt-font); color: #64748b; }
  @bottom-center { content: counter(page) " / " counter(pages); font: 9pt var(--rpt-font); color: #64748b; } }
* { box-sizing: border-box; }
html { background: #e9eef5; }
body { margin: 0; font-family: var(--rpt-font); font-size: var(--rpt-size-body); color: var(--rpt-text); line-height: 1.5;
       font-variant-numeric: tabular-nums; }
.sheet { width: 210mm; min-height: 297mm; margin: 8mm auto; padding: 14mm 13mm 16mm; background: var(--rpt-page);
         box-shadow: 0 1px 4px rgba(15,23,42,.15); page-break-after: always; break-after: page; position: relative; }
.sheet:last-child { page-break-after: auto; break-after: auto; }
.rk { font-size: var(--rpt-size-min); color: var(--rpt-text-subtle); margin-bottom: 1mm; }
h1 { font-size: 16pt; margin: 0 0 1mm; letter-spacing: -.02em; }
h2 { font-size: var(--rpt-size-h2); margin: 6mm 0 2mm; padding-left: 2.5mm; border-left: 1.2mm solid var(--rpt-primary); }
.meta { display: flex; flex-wrap: wrap; gap: 1mm 5mm; font-size: var(--rpt-size-min); color: var(--rpt-text-muted); margin-bottom: 3mm; }
.meta b { color: var(--rpt-text); font-weight: 600; }
.badge-ex { display: inline-block; font-size: var(--rpt-size-min); color: var(--rpt-warn-text); background: var(--rpt-warn-bg);
            padding: .3mm 2mm; border-radius: 1mm; margin-bottom: 1.5mm; }
.summary { background: var(--rpt-surface); border: .3mm solid var(--rpt-line); border-radius: 1.5mm; padding: 3mm 4mm; margin: 0; }
.summary li { margin: .6mm 0 .6mm 4mm; }
.kpis { display: grid; grid-template-columns: repeat(3, 1fr); gap: 2.5mm; margin-top: 3mm; }
.kpi { border: .3mm solid var(--rpt-line); border-radius: 1.5mm; padding: 2mm 3mm; }
.kpi .lbl { font-size: var(--rpt-size-min); color: var(--rpt-text-muted); }
.kpi .note { font-size: var(--rpt-size-min); color: var(--rpt-text-subtle); }
.kpi .val { font-size: 15pt; font-weight: 700; letter-spacing: -.02em; }
.kpi .val small { font-size: 9.5pt; font-weight: 500; color: var(--rpt-text-muted); margin-left: 1mm; }
.kpi .cmp { font-size: var(--rpt-size-min); color: var(--rpt-text-muted); }
table { width: 100%; border-collapse: collapse; font-size: 9.5pt; }
th { background: var(--rpt-surface); font-weight: 600; color: var(--rpt-text-muted); text-align: left; }
th, td { border-bottom: .3mm solid var(--rpt-line); padding: 1.1mm 2mm; vertical-align: middle; }
td.n, th.n { text-align: right; white-space: nowrap; }
tr.hl td { background: var(--rpt-warn-bg); }
.tnote { font-size: var(--rpt-size-min); color: var(--rpt-text-subtle); margin-top: 1mm; }
.chip { display: inline-block; font-size: var(--rpt-size-min); line-height: 1.6; padding: 0 1.8mm; border-radius: 1mm; white-space: nowrap; }
.chip.warn { background: var(--rpt-warn-bg); color: var(--rpt-warn-text); }
.chip.info { background: var(--rpt-info-bg); color: var(--rpt-info-text); }
.chip.neutral { background: var(--rpt-neutral-bg); color: var(--rpt-neutral-text); }
.ic { width: 3.2mm; height: 3.2mm; vertical-align: -0.6mm; margin-right: .8mm; }
.chip.warn .ic { color: var(--rpt-warn-icon); }
.grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 4mm; }
.box { border: .3mm solid var(--rpt-line); border-radius: 1.5mm; padding: 2.5mm 3mm; }
ul.plain { margin: 0; padding-left: 4mm; } ul.plain li { margin: .5mm 0; }
.fine { font-size: var(--rpt-size-min); color: var(--rpt-text-subtle); }
.review td { height: 9mm; }
svg.chart { width: 100%; height: auto; display: block; }
svg.chart text { font-family: var(--rpt-font); font-size: 9pt; fill: #475569; }
svg.chart .v-cur { fill: #0f172a; font-weight: 600; }
.legend { display: flex; gap: 4mm; font-size: var(--rpt-size-min); color: var(--rpt-text-muted); justify-content: flex-end; }
.legend i { display: inline-block; width: 3mm; height: 3mm; margin-right: 1mm; vertical-align: middle; border-radius: .5mm; }
.wide table { font-size: 9pt; } .wide th, .wide td { padding: 1mm .8mm; }
.relation { font-size: 10.5pt; background: var(--rpt-surface); padding: 2mm 3mm; border-radius: 1.5mm; margin-top: 2mm; }
@media print { html { background: #fff; } .sheet { margin: 0; padding: 0; box-shadow: none; width: auto; min-height: auto; } }
"""


def delta(n):  # 증감 표시: ▲▼ + 부호, 색 없음
    d = n["display"]
    if n["value"] is None:
        return e(d)
    arrow = "▲" if n["value"] > 0 else "▼" if n["value"] < 0 else "–"
    return f"{arrow} {e(d)}{e(n['display_unit'] or '')}"


def v(n, unit=True):
    if n is None:
        return "—"
    u = n.get("display_unit") if unit and n["value"] is not None else None
    return e(n["display"]) + (f" <small>{e(u)}</small>" if u else "")


def cell(n):
    return f'<td class="n">{e(n["display"]) if n else "—"}</td>'


def chip(kind, word, icon=None):
    icon = icon or ("warn" if kind == "warn" else "info" if kind == "info" else "dash")
    return f'<span class="chip {kind}">{ICON[icon]}{e(word)}</span>'


def nice(x):  # 눈금 4칸이 깔끔한 수가 되도록 위 끝을 고른다(예: 0·300·600·900·1,200)
    import math

    step = x / 4
    p = 10 ** math.floor(math.log10(step))
    return 4 * next(m * p for m in (1, 2, 2.5, 3, 4, 5, 6, 8, 10) if m * p >= step)


def tick(v):
    return f"{v:,.0f}" if abs(v - round(v)) < 1e-9 else f"{v:,.1f}"


def bar_chart(
    labels,
    cur,
    prev,
    w=720,
    h=170,
    cur_lbl=None,
    prev_lbl=None,
    cur_disp=None,
    prev_disp=None,
    label_idx=None,
    highlight=None,
):
    """막대 그래프. 묶음(이번·비교)이면 값 라벨은 이번 값만 묶음 가운데 위에, 한 계열이면 label_idx 의 값만 단다
    (A4 폭에서 9pt 라벨이 겹치지 않게. 모든 값은 표에 있다)."""
    vals = [x for x in cur + (prev or []) if x is not None]
    top = nice(max(vals) * 1.12) if vals else 1
    left, plot_h = 60, h - 26 - 16
    n = len(labels)
    gw = (w - left - 6) / n
    bw = gw * (0.34 if prev else 0.56)
    out = [f'<svg class="chart" viewBox="0 0 {w} {h}" role="img">']
    for k in range(5):
        y = 16 + plot_h * k / 4
        out.append(f'<line x1="{left}" x2="{w - 4}" y1="{y:.1f}" y2="{y:.1f}" stroke="#e2e8f0"/>')
        out.append(f'<text x="{left - 6}" y="{y + 3:.1f}" text-anchor="end">{tick(top * (1 - k / 4))}</text>')
    for i, lab in enumerate(labels):
        x0 = left + gw * i + (gw - (bw * 2 + 3 if prev else bw)) / 2
        tallest = 0
        for j, series in enumerate((cur, prev)):
            if series is None:
                continue
            val = series[i]
            x = x0 + j * (bw + 3)
            if val is None:
                out.append(f'<text x="{x + bw / 2:.1f}" y="{16 + plot_h - 3:.1f}" text-anchor="middle">·</text>')
                continue
            bh = plot_h * val / top
            tallest = max(tallest, bh)
            color = (
                "#b7c0cd"
                if j == 1
                else ("#0052eb" if highlight and i in highlight else "#98c8fc" if highlight else "#1466db")
            )
            out.append(
                f'<rect x="{x:.1f}" y="{16 + plot_h - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{color}" rx="1.5"/>'
            )
        show = cur[i] is not None and (label_idx is None or i in label_idx)
        if show:
            cx = left + gw * i + gw / 2
            anchor = "middle"
            if not prev and i in (0, n - 1):  # 끝 라벨은 바깥쪽 정렬 + 이웃 막대보다 위
                cx, anchor = (x0, "start") if i == 0 else (x0 + bw, "end")
                nb = cur[1] if i == 0 else cur[n - 2]
                tallest = max(tallest, plot_h * (nb or 0) / top)
            out.append(
                f'<text class="v-cur" x="{cx:.1f}" y="{16 + plot_h - tallest - 4:.1f}" text-anchor="{anchor}">'
                f"{e(cur_disp[i]) if cur_disp else tick(cur[i])}</text>"
            )
        out.append(f'<text x="{left + gw * i + gw / 2:.1f}" y="{h - 8}" text-anchor="middle">{e(lab)}</text>')
    out.append("</svg>")
    leg = ""
    if cur_lbl:
        leg = (
            f'<div class="legend"><span><i style="background:#1466db"></i>{e(cur_lbl)}</span>'
            + (f'<span><i style="background:#b7c0cd"></i>{e(prev_lbl)}</span>' if prev_lbl else "")
            + "</div>"
        )
    return leg + "".join(out)


def line_chart(labels, vals, w=720, h=150, disp=None, label_idx=None):
    top = nice(max(vals) * 1.15) * 3 / 4  # 선 그래프는 3칸
    left, plot_h = 60, h - 26 - 24
    n = len(labels)
    gw = (w - left - 30) / (n - 1)
    pts = [(left + 10 + gw * i, 24 + plot_h * (1 - x / top)) for i, x in enumerate(vals)]
    out = [f'<svg class="chart" viewBox="0 0 {w} {h}" role="img">']
    for k in range(4):
        y = 24 + plot_h * k / 3
        out.append(f'<line x1="{left}" x2="{w - 4}" y1="{y:.1f}" y2="{y:.1f}" stroke="#e2e8f0"/>')
        out.append(f'<text x="{left - 6}" y="{y + 3:.1f}" text-anchor="end">{tick(top * (1 - k / 3))}</text>')
    out.append(
        '<polyline fill="none" stroke="#0052eb" stroke-width="2" points="'
        + " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        + '"/>'
    )
    for i, ((x, y), val, lab) in enumerate(zip(pts, vals, labels, strict=True)):
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.6" fill="#fff" stroke="#0052eb" stroke-width="1.6"/>')
        if label_idx is None or i in label_idx:
            anchor = "start" if i == 0 else "end" if i == n - 1 else "middle"
            out.append(
                f'<text class="v-cur" x="{x + (4 if i == 0 else -4 if i == n - 1 else 0):.1f}" y="{y - 7:.1f}" text-anchor="{anchor}">{e(disp[i]) if disp else tick(val)}</text>'
            )
        out.append(f'<text x="{x:.1f}" y="{h - 6}" text-anchor="middle">{e(lab)}</text>')
    out.append("</svg>")
    return "".join(out)


def header(b, kind_label, page, pages):
    return f'<div class="rk">{kind_label} · {e(b["period"]["start"])}~{e(b["period"]["end"])} · {page}/{pages}쪽</div>'


def head_block(b):
    bs = b["basis"]
    mode = "일반" if bs["mode"] == "normal" else "모의 수집"
    t = b["title"]
    main, ex = (t.split(" [", 1) + [""])[:2]
    return (
        (f'<div class="badge-ex">{e(ex.rstrip(chr(93)))}</div>' if ex else "") + f"<h1>{e(main)}</h1>"
        f'<div class="meta"><span>대상 기간 <b>{e(b["period"]["start"])} ~ {e(b["period"]["end"])}</b> ({b["period"]["days"]}일)</span>'
        f"<span>자료 기준 <b>~{e(bs['data_until'])} · {mode}</b></span>"
        f"<span>대상 설비 <b>{e(b['facilities']['label'])}</b></span>"
        f"<span>생성 일시 <b>{e(bs['generated_at'][:16].replace('T', ' '))}</b></span></div>"
        '<ol class="summary">' + "".join(f"<li>{e(s)}</li>" for s in b["summary_sentences"]) + "</ol>"
    )


def kpi_cards(b):
    out = ['<div class="kpis">']
    for k in b["kpis"]:
        cmp = ""
        if k["compare"]:
            c = k["compare"][0]
            lbl = {"prev_week": "전주", "prev_month": "전월", "prev_year_ytd": "전년 동일 누계"}.get(c["to"], c["to"])
            base = " · 공통 설비" if c["facility_basis"] == "common" else ""
            cmp = (
                f'<div class="cmp">{lbl} 비교 불가</div>'
                if c["change"]["value"] is None
                else f'<div class="cmp">{lbl} {v(c["value"], False)} · {delta(c["change"])}{base}</div>'
            )
        if k["key"] == "alerts":
            sec = k["secondary"]
            cmp = f'<div class="cmp">{chip("info", "정보 " + sec["value"]["display"] + "건 별도")}</div>'
        note = f'<div class="note">{e(k["label_note"])}</div>' if k["label_note"] else ""
        warn = ICON["warn"] if k["key"] == "alerts" and k["value"]["value"] else ""
        out.append(
            f'<div class="kpi"><div class="lbl">{warn}{e(k["label"])}</div>{note}<div class="val">{v(k["value"])}</div>{cmp}</div>'
        )
    out.append("</div>")
    return "".join(out)


def checks_block(b):
    c = b["checks"]
    lv = c["alerts"]["by_level"]
    items = c["alerts"]["items"]
    req = [a for a in items if a["level"] == "확인 요청"]
    info = {}
    for a in items:
        if a["level"] == "정보":
            info.setdefault((a["type_label"], a["start"], a["end"]), []).append(a)
    rows = "".join(
        f"<tr><td>{chip('warn', '확인 요청')}</td><td>{e(a['type_label'])}</td><td>{e(a['facility_id'])}</td>"
        f'<td>{e(a["start"])}{"" if a["start"] == a["end"] else " ~ " + e(a["end"])}</td><td class="n">{a["days_in_period"]}</td></tr>'
        for a in req
    )
    rows += "".join(  # 정보 알림은 유형·기간별 한 줄(설비는 나열)
        f"<tr><td>{chip('info', '정보')}</td><td>{e(lbl)}</td><td>{e('·'.join(x['facility_id'] for x in grp))}</td>"
        f'<td>{e(s)}{"" if s == t else " ~ " + e(t)}</td><td class="n">{grp[0]["days_in_period"]}</td></tr>'
        for (lbl, s, t), grp in info.items()
    )
    le = c["low_efficiency"]
    le_cell = chip("neutral", "미적용 · 기능 적용 전") if le["status"] == "not_applied" else str(le["facility_days"])
    return (
        f'<table><tr><th>구분</th><th class="n">결과</th><th>표시 단위</th></tr>'
        f'<tr><td>{chip("warn", "확인 요청")}</td><td class="n">{lv["확인 요청"]}</td><td>알림 건</td></tr>'
        f'<tr><td>{chip("info", "정보")}</td><td class="n">{lv["정보"]}</td><td>알림 건</td></tr>'
        f'<tr><td>행 누락</td><td class="n">{c["missing_rows"]["facility_days"]}</td><td>설비·일(보간하지 않음)</td></tr>'
        f'<tr><td>발전량 0 기록</td><td class="n">{c["zero_records"]["facility_days"]}</td><td>설비·일</td></tr>'
        f'<tr><td>효율 저하일 탐지(원인 미확인)</td><td class="n">{le_cell}</td><td>설비·일</td></tr>'
        f'<tr><td>용량 변경</td><td class="n">{c["capacity_changes"]["count"]}</td><td>건(등록 기록값 변경)</td></tr></table>'
        f'<div class="tnote">{e(c["note"])}</div>'
        + (
            f'<table style="margin-top:2mm"><tr><th>등급</th><th>알림</th><th>설비</th><th>기간</th><th class="n">기간 안 일수</th></tr>{rows}</table>'
            if rows
            else '<p class="fine">대상 기간과 겹치는 알림이 없습니다.</p>'
        )
    )


def facility_table(b, monthly=False):
    rows = "".join(
        f'<tr><td>{e(r["facility_id"])} <span class="fine">{e(r["name"])}</span></td>{cell(r["capacity"])}'
        f'<td class="n">{e(r["capacity_record_date"][5:].replace("-", "."))}</td>{cell(r["generation"])}{cell(r["capacity_factor"])}'
        f'<td class="n">{r["days_recorded"]} / {r["days_expected"]}</td>'
        f'<td class="n">{delta(r["change"]) if r["change"] else "—"}</td></tr>'
        for r in b["facility_table"]
    )
    return (
        '<table><tr><th>설비</th><th class="n">기록 용량 kW</th><th class="n">기록일</th><th class="n">발전량 MWh</th>'
        '<th class="n">평균 이용률 %<div class="fine">설비-일 단순평균</div></th><th class="n">기록일수</th>'
        f'<th class="n">{"전월" if monthly else "전주"} 대비</th></tr>{rows}</table>'
        '<div class="tnote">용량은 보고서 종료일 이하 마지막 기록값입니다. 첫 기록일 이전 날짜는 기록일수에 넣지 않습니다. '
        "표시값 반올림으로 합계와 다를 수 있습니다.</div>"
    )


def limits_block(b):
    lim = b["limits"]
    return (
        '<h2>한계·유의사항</h2><ul class="plain">'
        + "".join(f'<li>{e(c["text"])} <span class="fine">({e(c["code"])})</span></li>' for c in lim["caveats"])
        + "".join(f"<li>{e(t)}</li>" for t in lim["fixed"])
        + "</ul>"
        + "".join(f'<p class="fine">{e(t)}</p>' for t in b["footnotes"])
    )


def basis_block(b):
    ver = "".join(
        f"<tr><td>{e(x['label'])}</td><td>{chip(STATUS[x['result']][1], STATUS[x['result']][2], STATUS[x['result']][0])}</td></tr>"
        for x in b["verification"]
    )
    files = "".join(f"<li>{e(f['file'])} — {e(f['use'])}</li>" for f in b["sources"]["files"])
    return (
        f'<div class="grid2"><div><h2>계산·검증 근거</h2><table><tr><th>검사</th><th>결과</th></tr>{ver}</table></div>'
        f'<div><h2>자료 출처</h2><ul class="plain">{files}</ul><p class="fine">{e(b["sources"]["attribution"])}</p>'
        f'<p class="fine">고유 키 {e(b["basis"]["report_key"][:12])}… · 계산 {e(b["basis"]["versions"]["calc"])} · '
        f"템플릿 {e(b['basis']['versions']['template'])}</p></div></div>"
    )


def review_block(b):
    return (
        f"<h2>{e(b['review_box']['title'])}</h2>"
        '<table class="review"><tr><th style="width:40%">내용</th><th>담당</th><th>예정일</th><th>결과</th></tr>'
        + "<tr><td></td><td></td><td></td><td></td></tr>" * 3
        + "</table>"
    )


def tail_blocks(b):
    return limits_block(b) + basis_block(b) + review_block(b)


def weekly_pages(b):
    d = b["daily"]
    labels = [f"{r['date'][5:].replace('-', '.')}({r['weekday']})" for r in d]
    cur = [r["generation"]["value"] for r in d]
    prev = [r["prev_same_weekday"]["value"] for r in d]
    rows = "".join(
        f'<tr class="{"hl" if "missing_row" in r["flags"] else ""}"><td>{e(r["date"])} ({r["weekday"]})</td>{cell(r["generation"])}'
        f'{cell(r["prev_same_weekday"])}<td class="n">{r["facilities_recorded"]} / {r["facilities_expected"]}</td>'
        f'<td class="n">{e(r["irradiance"]["display"])}</td><td class="n">{e(r["precipitation"]["display"])}</td>'
        f"<td>{chip('warn', '행 누락') if 'missing_row' in r['flags'] else ''}</td></tr>"
        for r in d
    )
    p1 = (
        f'<section class="sheet">{header(b, "주간 팀내", 1, 3)}{head_block(b)}{kpi_cards(b)}'
        f"<h2>일별 발전량 비교 (MWh)</h2>"
        f"{bar_chart(labels, cur, prev, h=150, cur_lbl='이번 주', prev_lbl='전주 같은 요일', cur_disp=[r['generation']['display'] for r in d], prev_disp=[r['prev_same_weekday']['display'] for r in d])}"
        '<h2>일별 상세</h2><table><tr><th>날짜</th><th class="n">발전량 MWh</th><th class="n">전주 같은 요일 MWh</th>'
        f'<th class="n">기록 설비</th><th class="n">일사 MJ/m²</th><th class="n">강수 mm</th><th>비고</th></tr>{rows}</table>'
        '<div class="tnote">기상은 보령 ASOS 관측소 값이며 현장 측정값이 아닙니다. 행이 없는 날은 보간하지 않습니다.</div>'
        "</section>"
    )
    smp = b["smp"]
    low = "".join(
        f"<tr><td>{x['rank']}</td><td>{e(x['date'])}</td>{cell(x['generation'])}</tr>" for x in b["checks"]["low_days"]
    )
    p2 = (
        f'<section class="sheet">{header(b, "주간 팀내", 2, 3)}'
        f"<h2>설비별 실적</h2>{facility_table(b)}"
        f'<div class="grid2"><div><h2>발전량이 낮은 일자</h2><table><tr><th>순위</th><th>날짜</th><th class="n">발전량 MWh</th></tr>{low}</table>'
        '<div class="tnote">전체 설비 합계 하위 3일이며, 이상 판정이 아닙니다.</div></div>'
        f'<div><h2>SMP</h2><table><tr><th>{e(smp["label"])}</th><th class="n">원/kWh</th></tr>'
        f"<tr><td>이번 주</td>{cell(smp['current'])}</tr><tr><td>전주</td>{cell(smp['compare'][0]['value'])}</tr></table></div></div>"
        f"<h2>확인사항</h2>{checks_block(b)}</section>"
    )
    p3 = f'<section class="sheet">{header(b, "주간 팀내", 3, 3)}{tail_blocks(b)}</section>'
    return p1 + p2 + p3


def monthly_pages(b):
    tr = b["trend_13m"]
    labels = [m["month"][2:].replace("-", ".") for m in tr]
    gen = [m["generation"]["value"] for m in tr]
    settle = [m["settlement"]["value"] / 10000 for m in tr]  # 그래프 높이용. 라벨은 display 를 쓴다
    comp = {c["key"]: c for c in b["comparisons"]}
    g = next(k for k in b["kpis"] if k["key"] == "generation")
    y = next(k for k in b["kpis"] if k["key"] == "ytd_generation")
    cmp_rows = ""
    for c, lbl in (
        (g["compare"][0], "전월 대비(총량)"),
        (g["compare"][1], "전월 대비(일평균)"),
        (g["compare"][2], "전년 동월 대비"),
        (y["compare"][0], "전년 동일 누계 대비(총량)"),
        (y["compare"][1], "전년 동일 누계 대비(일평균)"),
    ):
        cc = comp[c["to"]]
        cmp_rows += (
            f'<tr><td>{lbl}</td>{cell(c["current"])}{cell(c["value"])}<td class="n">{delta(c["change"])}</td>'
            f'<td class="fine">{e(cc["start"])}~{e(cc["end"])} ({cc["days"]}일){" · 공통 설비" if c["facility_basis"] == "common" else ""}</td></tr>'
        )
    changed = [m["month"] for m in tr if m["composition_changed"]]
    mark = {0, len(tr) - 1} if len(tr) == 13 else {len(tr) - 1}

    def trend_part(lo, hi):
        ms, ls = tr[lo:hi], labels[lo:hi]
        return (
            '<table style="margin-bottom:2mm"><tr><th style="width:33mm">월</th>'
            + "".join(f'<th class="n">{e(x)}</th>' for x in ls)
            + "</tr><tr><td>발전량(MWh)</td>"
            + "".join(cell(m["generation"]) for m in ms)
            + "</tr><tr><td>추정 정산액(만 원)</td>"
            + "".join(cell(m["settlement"]) for m in ms)
            + "</tr><tr><td>설비 수</td>"
            + "".join(f'<td class="n">{m["facility_count"]}</td>' for m in ms)
            + "</tr></table>"
        )

    trend_tbl = trend_part(0, 7) + trend_part(7, len(tr))
    p1 = (
        f'<section class="sheet">{header(b, "월간 운영진", 1, 4)}{head_block(b)}{kpi_cards(b)}'
        f"<h2>최근 13개월 발전량 (MWh)</h2>{bar_chart(labels, gen, None, h=165, cur_disp=[m['generation']['display'] for m in tr], label_idx=mark, highlight={len(tr) - 1})}"
        + (
            f'<div class="tnote">{", ".join(changed)}부터 설비 구성이 바뀌었습니다(대상 설비 수 변경).</div>'
            if changed
            else ""
        )
        + f"<h2>최근 13개월 추정 정산액 (만 원)</h2>{line_chart(labels, settle, disp=[m['settlement']['display'] for m in tr], label_idx=mark)}"
        '<div class="tnote">그래프에는 당월·전년 동월 값만 적었습니다. 13개월 값은 부록 C 표에 있습니다. 자료가 없는 달은 0으로 잇지 않습니다.</div>'
        "</section>"
    )
    hq = "".join(
        f'<tr><td>{e(r["hq"])}</td>{cell(r["generation"])}{cell(r["prev_generation"])}<td class="n">{delta(r["change"])}</td>'
        f"{cell(r['ytd_generation'])}{cell(r['share'])}</tr>"
        for r in b["hq_table"]
    )
    sc = b["settlement_change"]
    sc_rows = "".join(
        f"<tr><td>{e(r['label'])}</td>{cell(r['settlement'])}{cell(r['generation'])}{cell(r['unit_price'])}"
        f"{cell(r['smp_daytime_mean'])}</tr>"
        for r in sc["rows"]
    )
    p2 = (
        f'<section class="sheet">{header(b, "월간 운영진", 2, 4)}'
        '<h2>주요 지표 비교</h2><table><tr><th>비교</th><th class="n">이번 값 MWh</th><th class="n">비교 값 MWh</th>'
        f'<th class="n">증감</th><th>비교 기간</th></tr>{cmp_rows}</table>'
        '<div class="tnote">일평균은 날짜별 설비 합계의 평균이며, 누락 영향을 보정한 값이 아닙니다.</div>'
        '<h2>본부별 실적</h2><table><tr><th>본부</th><th class="n">당월 MWh</th><th class="n">전월 MWh</th><th class="n">전월 대비</th>'
        f'<th class="n">연 누계 MWh</th><th class="n">비중 %</th></tr>{hq}</table>'
        + (
            '<div class="tnote">'
            + " ".join(
                f"{e(r['hq'])} 전월 대비는 {'·'.join(r['compare_facility_ids'])} 기준입니다."
                for r in b["hq_table"]
                if r["compare_facility_ids"]
            )
            + "</div>"
            if any(r["compare_facility_ids"] for r in b["hq_table"])
            else ""
        )
        + '<h2>추정 정산액 변화</h2><table><tr><th>구분</th><th class="n">추정 정산액 만 원</th><th class="n">발전량 MWh</th>'
        f'<th class="n">추정 정산단가 원/kWh</th><th class="n">SMP 주간평균의 월평균 원/kWh<div class="fine">날짜별 단순평균</div></th></tr>{sc_rows}</table>'
        f'<div class="relation">{e(sc["relation_text"])}</div><p class="fine">{e(sc["footnote"])}</p>'
        f"{review_block(b)}</section>"
    )
    p3 = (
        f'<section class="sheet">{header(b, "월간 운영진 · 부록", 3, 4)}<h2>부록 A · 확인사항</h2>{checks_block(b)}'
        f"<h2>부록 B · 설비별 실적</h2>{facility_table(b, True)}"
        f'<h2>부록 C · 최근 13개월 추이</h2><div class="wide">{trend_tbl}</div></section>'
    )
    p4 = f'<section class="sheet">{header(b, "월간 운영진 · 부록", 4, 4)}{limits_block(b)}{basis_block(b)}</section>'
    return p1 + p2 + p3 + p4


def main() -> None:
    tokens = TOKENS.read_text(encoding="utf-8")
    pages = []
    for name in (
        "weekly_fake.json",
        "monthly_fake.json",
        "monthly_2026_composition_fake.json",
        "insufficient_weekly_fake.json",
    ):
        b = json.loads((EX / name).read_text(encoding="utf-8"))
        pages.append(weekly_pages(b) if b["kind"] == "weekly" else monthly_pages(b))
    html = (
        '<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>운영보고서 A4 시안</title><style>"
        + tokens
        + CSS.replace("PROJECT", PROJECT)
        + "</style></head><body>"
        + "".join(pages)
        + "</body></html>"
    )
    OUT.write_text(html, encoding="utf-8")
    print("wrote", OUT, len(html), "bytes")


if __name__ == "__main__":
    main()
