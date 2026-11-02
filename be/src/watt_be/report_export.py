"""운영보고서 출력: 저장된 본문(계약 v1.0) → HTML(Jinja2) → PDF(WeasyPrint). 입력은 본문 dict 하나뿐이다.

- 템플릿은 계산하지 않는다(display 문자열을 그대로 찍는다). 여기서는 표시용 묶음만 만든다:
  제목의 [예시] 꼬리표 분리, 그래프 좌표(report_charts), 알림 표 줄(정보 알림은 유형·기간별 한 줄).
- Jinja2: autoescape(본문 문장이 HTML 로 해석되지 않게), StrictUndefined(빠진 칸을 빈칸으로 넘기지 않고 오류),
  PackageLoader(be 이미지 안의 watt_be/templates).
- 글꼴은 be 이미지의 나눔고딕, 나눔에 없는 기호(▲▼−≈×Σ)는 DejaVu(#93).
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from typing import Any

from jinja2 import Environment, PackageLoader, StrictUndefined, TemplateNotFound

from .report_charts import bar_chart, line_chart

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


def _title_parts(title: str) -> tuple[str, str | None]:
    """'… 운영보고서 — 기간 [예시 · 가짜 값]' → (본 제목, 꼬리표)."""
    main, sep, tag = title.partition(" [")
    return main, tag.rstrip("]") if sep else None


def _span(start: str, end: str) -> str:
    return start if start == end else f"{start} ~ {end}"


def alert_rows(body: Mapping[str, Any]) -> list[dict[str, Any]]:
    """확인 요청은 한 줄씩, 정보는 (유형, 시작, 끝)마다 한 줄로 설비를 나열한다(시안과 같음)."""
    items = body["checks"]["alerts"]["items"]
    rows = [{"level": a["level"], "label": a["type_label"], "facilities": a["facility_id"],
             "span": _span(a["start"], a["end"]), "days": a["days_in_period"]}
            for a in items if a["level"] == "확인 요청"]  # fmt: skip
    groups: dict[tuple[str, str, str], list[Mapping[str, Any]]] = {}
    for a in items:
        if a["level"] == "정보":
            groups.setdefault((a["type_label"], a["start"], a["end"]), []).append(a)
    rows += [{"level": "정보", "label": label, "facilities": "·".join(x["facility_id"] for x in group),
              "span": _span(start, end), "days": group[0]["days_in_period"]}
             for (label, start, end), group in groups.items()]  # fmt: skip
    return rows


def _weekly_view(body: Mapping[str, Any]) -> dict[str, Any]:
    daily = body["daily"]
    labels = [f"{r['date'][5:].replace('-', '.')}({r['weekday']})" for r in daily]
    chart = bar_chart(
        labels,
        [r["generation"]["value"] for r in daily],
        [r["generation"]["display"] for r in daily],
        [r["prev_same_weekday"]["value"] for r in daily],
        legend=("이번 주", "전주 같은 요일"),
    )
    return {"chart": chart}


# 월간 주요 지표 비교 표의 줄 이름: (비교 대상, 기준) → 이름. 없는 조합은 비교 기간 이름 + "대비"
COMPARE_LABEL = {
    ("prev_month", "total"): "전월 대비(총량)",
    ("prev_month", "daily_mean"): "전월 대비(일평균)",
    ("prev_year_month", "total"): "전년 동월 대비",
    ("prev_year_ytd", "total"): "전년 동일 누계 대비(총량)",
    ("prev_year_ytd", "daily_mean"): "전년 동일 누계 대비(일평균)",
}


def compare_rows(body: Mapping[str, Any]) -> list[dict[str, Any]]:
    """발전량·연 누계 KPI 의 비교(이번·비교 값·증감)와 그 비교 기간. 비교할 수 없는 기간은 사유를 붙이고,
    어느 KPI 비교에도 안 쓰인 기간이 비교 불가면 사유만 한 줄로 둔다(첫 달처럼 연 누계 비교가 없을 때)."""
    periods = {p["key"]: p for p in body["comparisons"]}
    kpis = {k["key"]: k for k in body["kpis"]}
    rows, used = [], set()
    for key in ("generation", "ytd_generation"):
        for c in kpis.get(key, {}).get("compare") or []:
            p = periods[c["to"]]
            used.add(c["to"])
            rows.append({"label": COMPARE_LABEL.get((c["to"], c["basis"]), f"{p['label']} 대비"),
                         "current": c["current"], "value": c["value"], "change": c["change"],
                         "span": f"{p['start']}~{p['end']} ({p['days']}일)", "common": c["facility_basis"] == "common",
                         "reason": None if p["available"] else p["reason"]})  # fmt: skip
    rows += [{"label": p["label"], "current": None, "reason": p["reason"]}
             for key, p in periods.items() if key not in used and not p["available"]]  # fmt: skip
    return rows


def _monthly_view(body: Mapping[str, Any]) -> dict[str, Any]:
    trend = body["trend_13m"]
    labels = [m["month"][2:].replace("-", ".") + (" ◆" if m["composition_changed"] else "") for m in trend]
    mark = {i for i in (0, len(trend) - 1) if trend[i]["available"]}  # 그래프 값 라벨: 전년 동월·당월
    generation = [m["generation"]["value"] if m["available"] else None for m in trend]
    settlement = [m["settlement"]["value"] if m["available"] else None for m in trend]
    return {
        "chart_generation": bar_chart(
            labels, generation, [m["generation"]["display"] for m in trend], label_at=mark
        ),  # fmt: skip
        # 선 높이·눈금만 만 원 단위로(본문 display_unit 과 같게). 값 라벨은 display 그대로
        "chart_settlement": line_chart(
            labels,
            [None if v is None else v / 10000 for v in settlement],
            [m["settlement"]["display"] for m in trend],
            label_at=mark,
        ),  # fmt: skip
        "changed_months": [m["month"] for m in trend if m["composition_changed"]],
        "trend_parts": [trend[:7], trend[7:]],
        "compare_rows": compare_rows(body),
        "hq_notes": [(r["hq"], r["compare_facility_ids"]) for r in body["hq_table"] if r["compare_facility_ids"]],
    }


_VIEWS = {"weekly": _weekly_view, "monthly": _monthly_view}


def render_html(body: Mapping[str, Any]) -> str:
    kind = body["kind"]
    if kind not in _VIEWS:
        raise UnsupportedReport(kind)
    try:
        template = _env().get_template(f"report/{kind}.html.j2")
    except TemplateNotFound as exc:
        raise UnsupportedReport(kind) from exc
    main, tag = _title_parts(body["title"])
    view = {"title_main": main, "title_tag": tag, "alert_rows": alert_rows(body), **_VIEWS[kind](body)}
    return template.render(b=body, view=view)


def render_pdf(html: str) -> bytes:
    from weasyprint import HTML  # 무거운 import(pango). 출력할 때만 읽는다

    return HTML(string=html).write_pdf()


def filename(body: Mapping[str, Any], ext: str) -> str:
    """예: 운영보고서_주간_2025-04-14.pdf (BE 전달 자료 2-1절)."""
    return f"운영보고서_{KIND_LABEL.get(body['kind'], body['kind'])}_{body['period']['start']}.{ext}"
