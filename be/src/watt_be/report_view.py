"""운영보고서 PDF(report_export)와 한글(report_hwpx_fields)이 같이 쓰는 표시용 묶음. 계산하지 않는다(display 그대로).

- 제목의 [예시] 꼬리표 분리, 알림 표 줄(정보 알림은 유형·기간별 한 줄), 공문서 날짜 표기, □ 개요 세 줄.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def title_parts(title: str) -> tuple[str, str | None]:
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


def doc_date(iso: str) -> str:
    """'2026-11-02T…' → '2026. 11. 2.'(공문서 날짜 표기)."""
    y, m, d = iso[:10].split("-")
    return f"{y}. {int(m)}. {int(d)}."


def overview(body: Mapping[str, Any]) -> tuple[tuple[str, str], ...]:
    """□ 개요: (이름, 내용) 세 줄. 주간 본문은 본부별 표가 없어(null) 대상에 설비 수만 쓴다."""
    period, fac = body["period"], body["facilities"]
    by_hq = " · ".join(f"{h['hq']} {len(h['facility_ids'])}기" for h in body["hq_table"] or [])
    target = f"{by_hq}, 총 {fac['label']}" if by_hq else fac["label"]
    files = "·".join(f["file"].split("_", 1)[0] for f in body["sources"]["files"])
    return (
        ("대상", target),
        ("기간", f"{period['start']} ~ {period['end']} ({period['days']}일)"),
        ("자료", f"제공 데이터 {files}, 자료 기준일 {body['basis']['data_until']}"),
    )
