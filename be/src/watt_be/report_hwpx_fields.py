"""공문형 HWPX 칸 채우기: 저장된 월간 본문(계약 v1.0) → 칸 이름별 글자와 그래프 막대. 계산하지 않는다(display 그대로).

- 비교는 본문 kpis[].compare 중 총량(basis=total)만 쓴다. 공통 설비 비교면 비교 기간 칸에 '(공통)'을 붙이고,
  이번 값도 비교 기준 값(compare.current)을 쓴다(PDF 주요 지표 비교 표와 같음).
- 비교할 수 없는 기간(compare 없음 또는 비교 값 null)은 '비교 불가'로 두고 사유(comparisons[].reason)를 ※ 참고에 적는다.
  값 자체가 없는 KPI(첫 해 연 누계 등)는 '—' + 그 사유(value.reason)를 적는다.
- 원인은 쓰지 않는다. 확인사항은 알림 건수만, 정산액은 본문의 산술 관계 문장(relation_text)만 옮긴다.
- 공문 머리(수신자·결재·문서번호·주소)는 자료가 없어 양식의 [ ] 칸으로 둔다. 담당자·부서만 문서 작성자로 채운다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .report_export import title_parts

# 표 6줄과 그래프 막대: (KPI key, 비교 대상). 줄 이름·단위·값은 본문에서 읽는다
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
ALERT_NOTE = "원인은 판정하지 않으며, 알림별 내용은 PDF 보고서 부록 A에 있습니다."
EMPTY_NAME, EMPTY_TEAM = "[성명]", "[부서명]"  # 양식 빈칸 그대로(받는 사람이 한글에서 채운다)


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
class HwpxView:
    fields: Mapping[str, str]
    bars: tuple[Bar, ...]


def delta(n: Mapping[str, Any]) -> str:
    """PDF `_blocks.html.j2` delta 와 같은 표기: ▲ +4.10% · ▼ −2.66% · – 0.00%."""
    if n.get("value") is None:
        return n["display"]
    mark = "▲" if n["value"] > 0 else "▼" if n["value"] < 0 else "–"
    return f"{mark} {n['display']}{n.get('display_unit') or ''}"


def _with_unit(n: Mapping[str, Any]) -> str:
    unit = n.get("display_unit")
    return f"{n['display']} {unit}" if unit and n.get("value") is not None else n["display"]


def _compare(kpi: Mapping[str, Any], to: str) -> Mapping[str, Any] | None:
    return next((c for c in kpi.get("compare") or [] if c["to"] == to and c["basis"] == "total"), None)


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

    def label(self, to: str) -> str:
        return self.periods[to]["label"]

    def basis_label(self, to: str, c: Mapping[str, Any] | None) -> str:
        """표 칸·그래프 이름용 짧은 표기: '전월(공통)'. 몇 기 기준인지는 ※ 참고(본문 footnotes)에 있다."""
        return f"{self.label(to)}(공통)" if _common(c) else self.label(to)


def _common(c: Mapping[str, Any] | None) -> bool:
    return c is not None and c["facility_basis"] == "common"


def _item(b: _Body, key: str, targets: tuple[str, ...]) -> str:
    """'877.231 MWh (전월 대비 ▲ +4.10%, 전년 동월 대비 ▲ +9.36%)'. 공통 설비 비교면 증감 뒤에 '(공통 설비 기준)'."""
    parts = []
    for to in targets:
        c = b.compare(key, to)
        if c is None:
            parts.append(f"{b.label(to)} 비교 불가")
        else:
            parts.append(f"{b.label(to)} 대비 {delta(c['change'])}{'(공통 설비 기준)' if _common(c) else ''}")
    return f"{_with_unit(b.kpis[key]['value'])} ({', '.join(parts)})"


def _rows(b: _Body) -> dict[str, str]:
    out = {}
    for i, (key, to) in enumerate(TABLE_ROWS, 1):
        kpi, c = b.kpis[key], b.compare(key, to)
        b.note(kpi["label"], kpi["value"].get("reason"))  # 값이 없는 KPI(첫 해 연 누계 등)
        out |= {
            f"r{i}_name": kpi["label"],
            f"r{i}_unit": kpi["value"].get("display_unit") or "",
            f"r{i}_basis": b.basis_label(to, c),
            f"r{i}_compare": c["value"]["display"] if c else "—",
            f"r{i}_current": c["current"]["display"] if c else kpi["value"]["display"],
            f"r{i}_change": delta(c["change"]) if c else "비교 불가",
        }
    return out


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


def _date(iso: str) -> str:
    """'2026-11-02T…' → '2026. 11. 2.'(공문 날짜 표기)."""
    y, m, d = iso[:10].split("-")
    return f"{y}. {int(m)}. {int(d)}."


def hwpx_view(body: Mapping[str, Any], author: Author) -> HwpxView:
    b = _Body(body)
    main, tag = title_parts(body["title"])
    start = body["period"]["start"]
    sentences = body["summary_sentences"]
    files = body["sources"]["files"]
    fields = {
        "period": f"{start[:4]}년 {int(start[5:7])}월",
        "tag": f" [{tag}]" if tag else "",
        "title_main": main,
        "files": "·".join(f["file"].split("_", 1)[0] for f in files),
        "data_until": body["basis"]["data_until"],
        "summary": " ".join(sentences),
        "item_generation": _item(b, "generation", ("prev_month", "prev_year_month")),
        "item_settlement": _item(b, "settlement", ("prev_month",)),
        "item_smp": _item(b, "smp_daytime_mean", ("prev_month",)),
        "author": author.name or EMPTY_NAME,
        "team": author.team or EMPTY_TEAM,
        "generated": _date(body["basis"]["generated_at"]),
        "headline": sentences[0] if sentences else "",
        "subline": sentences[1] if len(sentences) > 1 else "",
        "alerts": " · ".join(f"{level} {n}건" for level, n in body["checks"]["alerts"]["by_level"].items())
        + f". {ALERT_NOTE}",
        "relation": body["settlement_change"]["relation_text"],
        **_rows(b),
    }
    bars = _bars(b)
    notes = [f"{label}: {reason}" for label, reason in b.reasons.items()]
    notes += [c["text"] for c in body["limits"]["caveats"]] + list(body["footnotes"])
    notes += [f"출처: 제공 데이터 {fields['files']}(파일별 쓰임은 PDF 보고서 부록 C).", body["sources"]["attribution"]]
    fields["notes"] = " ".join(notes)
    return HwpxView(fields, bars)
