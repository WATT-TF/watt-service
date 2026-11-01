"""Render a scoring result as Markdown: base metric table per run, item table, manual review list."""

from __future__ import annotations

from pathlib import Path
from typing import Any

LINE = {True: "충족", False: "미충족", None: "수동 확인 후 결정"}
VERDICT = {"pass": "통과", "fail": "실패", "review": "확인 필요"}


def _points(score: dict[str, Any] | None, tag: str) -> str:
    if not score or score.get("range") is None:
        return "점수 없음"
    low, high = score["range"]
    return f"{low:.1f}점 [{tag}]" if abs(low - high) < 1e-9 else f"{low:.1f}~{high:.1f}점 [{tag}]"


def _run_label(run: dict[str, Any]) -> str:
    env = run["environment"]
    models = (env.get("recorded_models") or {}).get("by_model") or {}
    model = ", ".join(models) or "모델 기록 없음"
    commit = (env.get("git_commit") or "커밋 없음")[:7]
    return f"{Path(run['report']['path']).name} · 응답 기록 모델 {model} · {commit}"


def _metric_row(run: dict[str, Any]) -> str:
    m = run["metrics"]
    n, e, lim, r, s, t = (m[k] for k in ("numeric", "evidence", "limit", "refusal", "schema", "latency"))
    mean = "측정 없음" if t["mean_ms"] is None else f"{t['mean_ms'] / 1000:.2f}초"
    cells = [
        _run_label(run),
        "가능" if run["comparable"] else "비교 불가: " + ", ".join(run["issues"]),
        f"{n['pass']}/{n['total']} (확인 필요 {n['review']}) · {_points(n['score'], '명세')}",
        f"자동 {e['auto_ok']}/{e['total']} · 수동 채점 대기",
        f"{lim['pass']}/{lim['total']} · {_points(lim['score'], '가정')}",
        f"자동 {r['auto_ok_manual_pending']}/{r['total']} · 대안 문장 수동 확인 · {_points(r['score'], '가정')}",
        f"{s['first_pass']}/{s['total']} · {_points(s['score'], '가정')}",
        f"{mean} · {_points(t['score'], '명세')}",
    ]
    return "| " + " | ".join(cells) + " |"


def _item_rows(run: dict[str, Any]) -> list[str]:
    rows = [
        "| 문항 | status 기대→실제 | 수치 | 한계 | 거부 | 스키마 1차 | 시간(ms) | 사유 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for item in run["items"]:
        reasons = []
        for key in ("numeric", "limit", "refusal", "schema"):
            if item[key] and item[key]["verdict"] != "pass":
                reasons += [str(reason) for reason in item[key]["reasons"]]
        latency = item["latency"]
        ms = "제외(결과 없음)" if not latency["included"] else str(latency["ms"])
        cells = [
            item["query_id"],
            f"{item['expected_status']}→{item['actual_status'] or item['answer_state']}",
            VERDICT[item["numeric"]["verdict"]] if item["numeric"] else "-",
            VERDICT[item["limit"]["verdict"]],
            VERDICT[item["refusal"]["verdict"]] if item["refusal"] else "-",
            "통과" if item["schema"]["first_pass"] else "실패",
            ms,
            ", ".join(dict.fromkeys(reasons)) or "-",
        ]
        rows.append("| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |")
    return rows


def _spans_line(spans: dict[str, Any]) -> str:
    if not spans.get("available"):
        return "- 근거 추적: 제공 파일을 읽지 못해 데이터 기간 경계 날짜는 추적하지 않았다(해당 날짜는 '추적 안 됨'으로 남는다)."
    common = spans.get("common") or ["?", "?"]
    return (
        f"- 근거 추적: 데이터 기간 경계는 제공 파일에서 계산했다(공통 지원 기간 {common[0]}~{common[1]}, "
        f"설비 {spans.get('facilities')}기·열 {spans.get('columns')}개)."
    )


def render(result: dict[str, Any]) -> str:
    policy, expected = result["policy"], result["expected"]
    out = [
        f"# 채점 결과 — {result['label']}",
        "",
        f"- 생성 {result['generated_at']} · 채점 정책 `{policy['version']}` (sha256 `{policy['sha256'][:12]}`)",
        f"- 기대값 `{expected['sha256'][:12]}` (spec `{(expected['spec_sha256'] or '')[:12]}`) · "
        f"06 스키마 `{result['schema_sha256'][:12]}` · 허용 오차 ±{expected['tolerance'] * 100:g}%",
        "- 팀 기대값과 비교한 결과다. 평가자 정답표가 아니며 공식 점수로 쓰지 않는다.",
        _spans_line(result.get("data_spans") or {}),
        "- 수동 확인 대기는 0점이나 통과로 바꾸지 않았다. `a~b점`은 수동 확인 결과에 따른 하한~상한이다.",
        "- [명세]는 명세 07에 산식이 있는 점수, [가정]은 산식이 없어 비례로 계산한 내부 가정이다.",
        "",
        "## 기본 지표",
        "",
        "| 실행 | 비교 | 수치 정확도 | 근거 인용률 | 한계 명시율 | 거부 정확도 | 스키마 1차 통과 | 응답시간 |",
        "|---|---|---|---|---|---|---|---|",
        *[_metric_row(run) for run in result["runs"]],
        "",
        "| 실행 | 자동 소계 | 수동 대기 | 완료 / 실패 | 패널티 평균 | 과잉 거부 | 스키마 최종 통과 | 합격선(수치·한계·스키마·시간) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for run in result["runs"]:
        m, sc = run["metrics"], run["scores"]
        aux = m["latency"]["aux"]
        penalty = "-" if aux["penalty_mean_ms"] is None else f"{aux['penalty_mean_ms'] / 1000:.2f}초"
        lines = " · ".join(LINE[m[key]["pass_line_met"]] for key in ("numeric", "limit", "schema", "latency"))
        low, high = sc["auto_subtotal"]
        cells = [
            Path(run["report"]["path"]).name,
            f"{low:.1f}~{high:.1f} / {sc['auto_subtotal_max']}점",
            f"근거 {sc['manual_pending_points']}점",
            f"{aux['completed']} / {aux['failed']}",
            penalty,
            ", ".join(m["refusal"]["over_refusals"]) or "없음",
            f"{m['schema']['final_pass']}/{m['schema']['total']}",
            lines,
        ]
        out.append("| " + " | ".join(cells) + " |")
    for run in result["runs"]:
        out += ["", f"## {Path(run['report']['path']).name}", ""]
        if run["missing_items"]:
            out += [f"- 리포트에 없는 문항(실패로 셈): {', '.join(run['missing_items'])}", ""]
        out += _item_rows(run)
        out += ["", "### 수동 확인 목록", ""]
        out += [f"- {row['query_id']} {row['kind']}: {row['detail']}" for row in run["manual_review"]] or ["- 없음"]
    return "\n".join(out) + "\n"
