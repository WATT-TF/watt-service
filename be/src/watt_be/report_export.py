"""운영보고서 출력: 저장된 본문(계약 v1.0) → HTML(Jinja2) → PDF(WeasyPrint). 입력은 본문 dict 와 작성자(선택)뿐이다.

- 템플릿은 계산하지 않는다(display 문자열을 그대로 찍는다). 여기서는 표시용 묶음만 만든다:
  제목·개요·작성일(report_view, 한글 보고서와 같음), 그래프 좌표(report_charts), 알림 표 줄, 주요 지표 비교 줄.
- 모양은 한글(HWPX) 월간 보고서와 맞춘다: 결재란 → 제목 상자 → 작성일·작성자 → □ 개요 → □ 주요 실적 …, 표는 위아래 굵은 선.
- Jinja2: autoescape(본문 문장이 HTML 로 해석되지 않게), StrictUndefined(빠진 칸을 빈칸으로 넘기지 않고 오류),
  PackageLoader(be 이미지 안의 watt_be/templates).
- 글꼴은 be 이미지의 Pretendard GOV(#171), 없으면 나눔고딕·DejaVu.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from typing import Any

from jinja2 import Environment, PackageLoader, StrictUndefined, TemplateNotFound

from .report_charts import COMPARE_STRONG, CURRENT, bar_chart, change_chart, line_chart
from .report_hwpx_fields import Author, change_bars
from .report_view import alert_rows, doc_date, overview, title_parts

TEMPLATE_VERSION = "report-tpl-0.1"  # be 템플릿 판. 본문 basis.versions.template 과 같은 값으로 맞춘다
KIND_LABEL = {"weekly": "주간", "monthly": "월간"}


class UnsupportedReport(Exception):
    """이 종류의 템플릿이 없다."""


@lru_cache(maxsize=1)
def _env() -> Environment:
    return Environment(
        loader=PackageLoader("watt_be", "templates"),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def _weekly_view(body: Mapping[str, Any]) -> dict[str, Any]:
    daily = body["daily"]
    labels = [f"{r['date'][5:].replace('-', '.')}({r['weekday']})" for r in daily]
    chart = bar_chart(
        labels,
        [r["generation"]["value"] for r in daily],
        [r["generation"]["display"] for r in daily],
        [r["prev_same_weekday"]["value"] for r in daily],
        legend=("이번 주", "전주 같은 요일"),
        height=106,
    )
    return {"chart": chart}


def compare_rows(body: Mapping[str, Any]) -> list[dict[str, Any]]:
    """KPI(알림 제외)마다 본문 compare 를 한 줄씩: 지표(단위)·비교 기준·비교 기간·비교값·당월·증감.
    비교할 수 없는 기간은 사유를 붙이고, 어느 KPI 비교에도 안 쓰인 기간이 비교 불가면 사유만 한 줄로 둔다(첫 달 연 누계)."""
    periods = {p["key"]: p for p in body["comparisons"]}
    rows, used = [], set()
    for k in body["kpis"]:
        unit = k["value"].get("display_unit")
        for c in k.get("compare") or []:
            p = periods[c["to"]]
            used.add(c["to"])
            name = k["label"] + (" 일평균" if c["basis"] == "daily_mean" else "")
            rows.append({"label": f"{name} ({unit})" if unit else name, "period": p["label"],
                         "basis": p["label"] + ("(공통)" if c["facility_basis"] == "common" else ""),
                         "current": c["current"], "value": c["value"], "change": c["change"],
                         "span": f"{p['start']} ~ {p['end'][5:]}", "common": c["facility_basis"] == "common",
                         "reason": None if p["available"] else p["reason"]})  # fmt: skip
    rows += [{"label": p["label"], "current": None, "common": False, "reason": p["reason"]}
             for key, p in periods.items() if key not in used and not p["available"]]  # fmt: skip
    return rows


def _monthly_view(body: Mapping[str, Any]) -> dict[str, Any]:
    trend = body["trend_13m"]
    labels = [m["month"][2:].replace("-", ".") + (" ◆" if m["composition_changed"] else "") for m in trend]
    last = len(trend) - 1
    mark = {i for i in (0, last) if trend[i]["available"]}  # 그래프 값 라벨: 전년 동월·당월
    generation = [m["generation"]["value"] if m["available"] else None for m in trend]
    settlement = [m["settlement"]["value"] if m["available"] else None for m in trend]
    bars, rows = change_bars(body), compare_rows(body)
    return {
        "chart_generation": bar_chart(
            labels,
            generation,
            [m["generation"]["display"] for m in trend],
            height=112,
            label_at=mark,
            highlight={0: COMPARE_STRONG, last: CURRENT},
        ),  # fmt: skip
        # 선 높이·눈금만 만 원 단위로(본문 display_unit 과 같게). 값 라벨은 display 그대로
        "chart_settlement": line_chart(
            labels,
            [None if v is None else v / 10000 for v in settlement],
            [m["settlement"]["display"] for m in trend],
            label_at=mark,
            height=106,
        ),  # fmt: skip
        # 한글 보고서와 같은 막대(본문 change 값·display). 비교할 막대가 하나도 없으면(첫 달) 그리지 않는다
        "chart_change": change_chart([(b.label, b.value, b.display) for b in bars])
        if any(b.value is not None for b in bars)
        else None,
        "changed_months": [m["month"] for m in trend if m["composition_changed"]],
        "trend_parts": [trend[:7], trend[7:]],
        "compare_rows": rows,
        # 비교할 수 없는 기간의 사유는 표 칸이 아니라 ※ 로 한 번씩(한글 보고서와 같음)
        "compare_notes": list(
            dict.fromkeys((r["period"], r["reason"]) for r in rows if r["current"] is not None and r["reason"])
        ),
        "hq_notes": [(r["hq"], r["compare_facility_ids"]) for r in body["hq_table"] if r["compare_facility_ids"]],
    }


_VIEWS = {"weekly": _weekly_view, "monthly": _monthly_view}


MODE_LABEL = {"normal": "일반", "replay": "모의 수집"}


def _heading(body: Mapping[str, Any]) -> tuple[str, str | None]:
    """제목 상자 (큰 제목, 둘째 줄). 월간은 한글 보고서와 같은 '2026년 4월 태양광 운영실적 보고',
    주간은 본문 제목의 '—' 앞(이름)·뒤(기간)를 두 줄로 나눈다."""
    main, _ = title_parts(body["title"])
    if body["kind"] == "monthly":
        start = body["period"]["start"]
        return f"{start[:4]}년 {int(start[5:7])}월 태양광 운영실적 보고", None
    name, sep, period = main.partition(" — ")
    return name, period if sep else None


def _meta(body: Mapping[str, Any], author: Author | None) -> str:
    """작성일 · 작성자(한글 보고서와 같은 표기). 작성자를 모르면 날짜만."""
    date = doc_date(body["basis"]["generated_at"])
    if author is None or not author.name:
        return date
    return f"{date} · 작성 {author.name}" + (f"({author.team})" if author.team else "")


def render_html(body: Mapping[str, Any], author: Author | None = None) -> str:
    kind = body["kind"]
    if kind not in _VIEWS:
        raise UnsupportedReport(kind)
    try:
        template = _env().get_template(f"report/{kind}.html.j2")
    except TemplateNotFound as exc:
        raise UnsupportedReport(kind) from exc
    title, sub = _heading(body)
    _, tag = title_parts(body["title"])
    items = list(overview(body))
    name, text = items[2]
    items[2] = (name, f"{text}({MODE_LABEL.get(body['basis']['mode'], body['basis']['mode'])})")
    view = {"title": title, "title_sub": sub, "title_tag": tag, "meta": _meta(body, author), "overview": items,
            "kind_label": KIND_LABEL[kind], "alert_rows": alert_rows(body), **_VIEWS[kind](body)}  # fmt: skip
    return template.render(b=body, view=view)


def render_pdf(html: str) -> bytes:
    from weasyprint import HTML  # 무거운 import(pango). 출력할 때만 읽는다

    return HTML(string=html).write_pdf()


def filename(body: Mapping[str, Any], ext: str) -> str:
    """예: 운영보고서_주간_2025-04-14.pdf (BE 전달 자료 2-1절)."""
    return f"운영보고서_{KIND_LABEL.get(body['kind'], body['kind'])}_{body['period']['start']}.{ext}"
