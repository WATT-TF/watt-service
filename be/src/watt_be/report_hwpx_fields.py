"""한글(HWPX) 월간 보고서 내용: 저장된 월간 본문(계약 v1.0) → 문단·표·그래프 막대. 계산하지 않는다(display 그대로).

- 비교는 본문 kpis[].compare 중 총량(basis=total)만 쓴다. 공통 설비 비교면 비교 기준 칸에 '(공통)'을 붙이고,
  당월 값도 비교 기준 값(compare.current)을 쓴다(PDF 주요 지표 비교 표와 같음).
- 비교할 수 없는 기간(compare 없음 또는 비교 값 null)은 '비교 불가'로 두고 사유(comparisons[].reason)를 ※ 참고에 적는다.
  값 자체가 없는 KPI(첫 해 연 누계 등)는 '—' + 그 사유(value.reason)를 적는다.
- 원인은 쓰지 않는다. 확인사항은 알림 목록(PDF 와 같은 묶음)과 정산액 산술 관계 문장(relation_text)만 옮긴다.
- 자료가 없는 칸(수신자·문서번호 등)은 만들지 않는다. 작성자 이름·부서가 없으면 그 부분을 뺀다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .report_export import alert_rows, title_parts

# 주요 지표 비교 표 줄과 그래프 막대: (KPI key, 비교 대상). 줄 이름·단위·값은 본문에서 읽는다
TABLE_ROWS = (
    ("generation", "prev_month"),
    ("generation", "prev_year_month"),
    ("capacity_factor", "prev_month"),
    ("settlement", "prev_month"),
    ("smp_daytime_mean", "prev_month"),
    ("ytd_generation", "prev_year_ytd"),
)
CHART_BARS = (
    ("generation", "prev_month"),
    ("generation", "prev_year_month"),
    ("smp_daytime_mean", "prev_month"),
    ("settlement", "prev_month"),
)
ALERT_NOTE = "원인은 판정하지 않습니다."
COMMON_NOTE = "(공통)은 비교하는 두 기간 모두 기록이 있는 설비만 합한 값이라, 당월 값이 전체 합계와 다를 수 있습니다."
FACILITY_NOTE = "용량은 보고서 종료일 이하 마지막 기록값입니다. 첫 기록일 이전 날짜는 기록일수에 넣지 않습니다."


@dataclass(frozen=True)
class Author:
    name: str | None
    team: str | None


@dataclass(frozen=True)
class Bar:
    label: str
    value: float | None  # 막대 길이(본문 change.value). None 이면 막대 없이 글자만
    display: str


@dataclass(frozen=True)
class Row:
    """표 한 줄. trend = 증감 칸 색(본문 change.value 부호, 없으면 None)."""

    cells: tuple[str, ...]
    trend: float | None = None


@dataclass(frozen=True)
class HwpxView:
    title: str  # '2025년 4월 태양광 운영실적 보고'
    tag: str | None  # '예시 · 가짜 값'
    meta: str  # '2026. 11. 2. · 작성 담당자A(데이터팀)'
    overview: tuple[tuple[str, str], ...]  # (이름, 내용)
    summary: tuple[str, ...]
    compare_rows: tuple[Row, ...]
    bars: tuple[Bar, ...]
    facility_rows: tuple[Row, ...] | None  # 본문 sections 에 facility 가 없으면 None
    alerts_line: str
    alert_rows: tuple[Row, ...]
    relation: str
    notes: tuple[str, ...]


def delta(n: Mapping[str, Any]) -> str:
    """PDF `_blocks.html.j2` delta 와 같은 표기: ▲ +4.10% · ▼ −2.66% · – 0.00%."""
    if n.get("value") is None:
        return n["display"]
    mark = "▲" if n["value"] > 0 else "▼" if n["value"] < 0 else "–"
    return f"{mark} {n['display']}{n.get('display_unit') or ''}"


def _compare(kpi: Mapping[str, Any], to: str) -> Mapping[str, Any] | None:
    return next((c for c in kpi.get("compare") or [] if c["to"] == to and c["basis"] == "total"), None)


def _common(c: Mapping[str, Any] | None) -> bool:
    return c is not None and c["facility_basis"] == "common"


class _Body:
    """본문에서 KPI·비교 기간을 찾고, 쓴 비교 기간 중 비교 불가 사유를 모은다."""

    def __init__(self, body: Mapping[str, Any]) -> None:
        self.kpis = {k["key"]: k for k in body["kpis"]}
        self.periods = {p["key"]: p for p in body["comparisons"]}
        self.reasons: dict[str, str] = {}

    def note(self, label: str, reason: str | None) -> None:
        if reason:
            self.reasons.setdefault(label, reason if reason.endswith(".") else f"{reason}.")

    def compare(self, key: str, to: str) -> Mapping[str, Any] | None:
        """쓸 수 있는 비교만 돌려준다. 비교 불가(항목 없음·비교 값 null)면 사유를 모으고 None."""
        c, period = _compare(self.kpis[key], to), self.periods[to]
        if c is not None and c["value"].get("value") is not None:
            return c
        self.note(period["label"], period.get("reason") or (c or {}).get("value", {}).get("reason"))
        return None

    def basis_label(self, to: str, c: Mapping[str, Any] | None) -> str:
        """표 칸·그래프 이름용 짧은 표기: '전월(공통)'. 몇 기 기준인지는 ※ 참고(본문 footnotes)에 있다."""
        label = self.periods[to]["label"]
        return f"{label}(공통)" if _common(c) else label


def _name(kpi: Mapping[str, Any]) -> str:
    unit = kpi["value"].get("display_unit")
    return f"{kpi['label']} ({unit})" if unit else kpi["label"]


def _compare_rows(b: _Body) -> tuple[Row, ...]:
    rows = []
    for key, to in TABLE_ROWS:
        kpi, c = b.kpis[key], b.compare(key, to)
        b.note(kpi["label"], kpi["value"].get("reason"))  # 값이 없는 KPI(첫 해 연 누계 등)
        if c is None:
            rows.append(Row((_name(kpi), b.basis_label(to, c), "—", kpi["value"]["display"], "비교 불가")))
        else:
            cells = (
                _name(kpi),
                b.basis_label(to, c),
                c["value"]["display"],
                c["current"]["display"],
                delta(c["change"]),
            )
            rows.append(Row(cells, c["change"].get("value")))
    return tuple(rows)


def _bars(b: _Body) -> tuple[Bar, ...]:
    bars = []
    for key, to in CHART_BARS:
        c = b.compare(key, to)
        label = f"{b.kpis[key]['label']} · {b.basis_label(to, c)}"
        if c is None:
            bars.append(Bar(label, None, "비교 불가"))
        else:
            ch = c["change"]
            bars.append(Bar(label, ch.get("value"), f"{ch['display']}{ch.get('display_unit') or ''}"))
    return tuple(bars)


def _facility_rows(body: Mapping[str, Any]) -> tuple[Row, ...] | None:
    if "facility" not in body["sections"]["included"]:
        return None
    rows = []
    for r in body["facility_table"]:
        change = r.get("change")
        cells = (
            r["facility_id"],
            r["name"],
            r["capacity"]["display"],
            r["generation"]["display"],
            r["capacity_factor"]["display"],
            f"{r['days_recorded']} / {r['days_expected']}",
            delta(change) if change else "—",
        )
        rows.append(Row(cells, change.get("value") if change else None))
    return tuple(rows)


def _overview(body: Mapping[str, Any]) -> tuple[tuple[str, str], ...]:
    period, fac = body["period"], body["facilities"]
    by_hq = " · ".join(f"{h['hq']} {len(h['facility_ids'])}기" for h in body["hq_table"])
    target = f"{by_hq}, 총 {fac['label']}" if by_hq else fac["label"]
    files = "·".join(f["file"].split("_", 1)[0] for f in body["sources"]["files"])
    return (
        ("대상", target),
        ("기간", f"{period['start']} ~ {period['end']} ({period['days']}일)"),
        ("자료", f"제공 데이터 {files}, 자료 기준일 {body['basis']['data_until']}"),
    )


def _date(iso: str) -> str:
    """'2026-11-02T…' → '2026. 11. 2.'(공문서 날짜 표기)."""
    y, m, d = iso[:10].split("-")
    return f"{y}. {int(m)}. {int(d)}."


def _meta(body: Mapping[str, Any], author: Author) -> str:
    date = _date(body["basis"]["generated_at"])
    if not author.name:
        return date
    return f"{date} · 작성 {author.name}" + (f"({author.team})" if author.team else "")


def _alerts_line(body: Mapping[str, Any]) -> str:
    counts = " · ".join(f"{level} {n}건" for level, n in body["checks"]["alerts"]["by_level"].items())
    return f"{counts}. {ALERT_NOTE}" if counts else f"알림 없음. {ALERT_NOTE}"


def _sources_note(body: Mapping[str, Any]) -> str:
    uses = ", ".join(f"{f['file'].split('_', 1)[0]} {f['use']}" for f in body["sources"]["files"])
    return f"출처: 제공 데이터 {uses}."


def hwpx_view(body: Mapping[str, Any], author: Author) -> HwpxView:
    b = _Body(body)
    _, tag = title_parts(body["title"])
    start = body["period"]["start"]
    compare_rows, bars = _compare_rows(b), _bars(b)
    notes = [f"{label}: {reason}" for label, reason in b.reasons.items()]
    notes += [c["text"] for c in body["limits"]["caveats"]] + list(body["footnotes"])
    notes += [_sources_note(body), body["sources"]["attribution"]]
    return HwpxView(
        title=f"{start[:4]}년 {int(start[5:7])}월 태양광 운영실적 보고",
        tag=tag,
        meta=_meta(body, author),
        overview=_overview(body),
        summary=tuple(body["summary_sentences"]),
        compare_rows=compare_rows,
        bars=bars,
        facility_rows=_facility_rows(body),
        alerts_line=_alerts_line(body),
        alert_rows=tuple(  # 설비 목록은 ', ' 로 이어 줄이 설비 번호 사이에서 바뀌게 한다
            Row((r["level"], r["label"], r["facilities"].replace("·", ", "), r["span"])) for r in alert_rows(body)
        ),
        relation=body["settlement_change"]["relation_text"],
        notes=tuple(notes),
    )
