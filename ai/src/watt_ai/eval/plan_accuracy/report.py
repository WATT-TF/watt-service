"""여러 run JSON → 비교표 markdown. 열 = run(라벨·데이터셋), 행 = 지표.

전체 표는 run마다 strict·lenient 두 열을 낸다(두 기준 값이 벌어진 만큼 = 서버 tool-call 파서 문제의 크기).
도구별·refuse 사유별·홀드아웃별 분해표와 오류 분석(혼동표·인자별 오류·미거부 문항)은 주 지표(strict) 기준이다.
오류 분석 필드가 없는 이전 run(v3 이하)은 `rescore`로 다시 채점하면 채워진다.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .scoring import CRITERIA, PRIMARY, REFUSE_REASONS

MISSED_REASON = "period_out_of_range"  # 미거부 문항 목록을 내는 사유
_NEEDS_RESCORE = "(오류 분석 필드 없음: `rescore`로 다시 채점)"


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.1f}%"


def _sec(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}s"


def _header(runs: Sequence[dict[str, Any]]) -> list[str]:
    titles = [f"{r['label']}<br>{r['dataset']['name']}" for r in runs]
    return ["| 지표 | " + " | ".join(titles) + " |", "|---|" + "---|" * len(runs)]


def _criteria_header(runs: Sequence[dict[str, Any]]) -> list[str]:
    titles = [f"{r['label']}<br>{r['dataset']['name']}<br>{name}" for r in runs for name in CRITERIA]
    return ["| 지표 | " + " | ".join(titles) + " |", "|---|" + "---|" * len(titles)]


def _row(name: str, cells: Sequence[str]) -> str:
    return f"| {name} | " + " | ".join(cells) + " |"


def eval_version(run: dict[str, Any]) -> str:
    """문항 파일·도구 목록 해시 앞 8자(`eval·tools`). eval 외 합성 세트는 `세트:` 접두. 기록 전 run은 `미기록`."""
    dataset = run["dataset"]
    if "sha256" not in dataset:
        return "미기록"
    version = f"{dataset['sha256'][:8]}·{dataset['tools_sha256'][:8]}"
    # 기본 평가(synthetic_eval)와 다른 합성 세트(예: eval_count)는 이름을 앞에 붙여 한눈에 구분한다
    split = dataset["name"].removeprefix("synthetic_")
    return version if not dataset["name"].startswith("synthetic_") or split == "eval" else f"{split}:{version}"


def _consistency_notes(runs: Sequence[dict[str, Any]]) -> list[str]:
    notes = []
    for name in sorted({r["dataset"]["name"] for r in runs}):
        versions = {eval_version(r) for r in runs if r["dataset"]["name"] == name}
        if len(versions) > 1:
            notes.append(
                f"- 주의: {name} eval 버전이 run마다 다르다({', '.join(sorted(versions))}). 직접 비교하지 않는다."
            )
    for key, label in (("prompt_version", "프롬프트 버전"), ("seed", "데이터 시드")):
        values = {str(r.get(key)) for r in runs}
        if len(values) > 1:
            notes.append(f"- 주의: run마다 {label}이 다르다({', '.join(sorted(values))}).")
    versions = {r["normalization"]["version"] for r in runs}
    if len(versions) > 1:
        notes.append(
            f"- 주의: 정규화 규칙 버전이 다르다({', '.join(sorted(versions))}). 인자 일치율을 직접 비교하지 않는다."
        )
    return notes


def compare_markdown(runs: Sequence[dict[str, Any]]) -> str:
    both = [(r, r["metrics"][name]) for r in runs for name in CRITERIA]  # 전체 표 열 순서
    lines = ["# 도구 계획 정확도 비교", "", f"## 전체 (주 지표: {PRIMARY})", "", *_criteria_header(runs)]
    lines += [
        _row("모델", [f"`{r['model']}`" for r, _ in both]),
        _row("문항 수", [str(x["overall"]["n"]) for _, x in both]),
        _row("도구 이름 일치율", [_pct(x["overall"]["tool_match"]) for _, x in both]),
        _row("인자 완전 일치율", [_pct(x["overall"]["args_exact"]) for _, x in both]),
        _row("스키마 유효율", [_pct(x["overall"]["schema_valid"]) for _, x in both]),
        _row("거부 오탐률(답할 질문을 거부)", [_pct(x["by_refuse_reason"]["false_refusal"]["rate"]) for _, x in both]),
        _row("거부 비율(전체)", [_pct(x["overall"]["refused_any"]) for _, x in both]),
        _row(
            "본문에서 찾은 호출(서버 파서 실패)",
            [str(x["overall"]["parse_sources"].get("content", 0)) for _, x in both],
        ),
        _row("요청 오류", [str(x["overall"]["request_errors"]) for _, x in both]),
        _row("평균 응답시간", [_sec(x["latency"]["mean_s"]) for _, x in both]),
        _row("p95 응답시간", [_sec(x["latency"]["p95_s"]) for _, x in both]),
        _row("프롬프트 버전 · 시드", [f"{r.get('prompt_version')} · {r.get('seed')}" for r, _ in both]),
        _row("정규화 규칙", [r["normalization"]["version"] for r, _ in both]),
        _row("eval 버전(문항·도구 sha256 앞 8자)", [eval_version(r) for r, _ in both]),
    ]
    m = [r["metrics"][PRIMARY] for r in runs]

    tools = sorted({t for x in m for t in x["by_tool"]})
    lines += ["", f"## 도구별 ({PRIMARY}: 인자 완전 일치 / 도구 이름 일치, n)", "", *_header(runs)]
    for tool in tools:
        cells = []
        for x in m:
            t = x["by_tool"].get(tool)
            cells.append("-" if t is None else f"{_pct(t['args_exact'])} / {_pct(t['tool_match'])} (n={t['n']})")
        lines.append(_row(f"`{tool}`", cells))

    lines += ["", f"## refuse 사유별 ({PRIMARY}: 재현율 / 정밀도, 정답 n)", "", *_header(runs)]
    for reason in REFUSE_REASONS:
        cells = []
        for x in m:
            r = x["by_refuse_reason"][reason]
            cells.append(
                f"{_pct(r['recall'])} / {_pct(r['precision'])} (n={r['expected_n']})" if r["expected_n"] else "-"
            )
        lines.append(_row(f"`{reason}`", cells))

    keys = sorted({k for x in m for k in x["by_holdout"]})
    lines += ["", f"## 홀드아웃 요소별 ({PRIMARY}: 인자 완전 일치, n)", "", *_header(runs)]
    for key in keys:
        cells = []
        for x in m:
            h = x["by_holdout"].get(key)
            cells.append("-" if h is None else f"{_pct(h['args_exact'])} (n={h['n']})")
        lines.append(_row(key, cells))

    lines += _error_analysis(runs)

    notes = _consistency_notes(runs)
    if notes:
        lines += ["", *notes]
    lines += ["", "채점 기준:", ""]
    lines += [f"- {name}: {runs[0]['criteria'][name]}" for name in CRITERIA]
    lines += ["", f"정규화 규칙({runs[0]['normalization']['version']}):", ""]
    lines += [f"{i}. {rule}" for i, rule in enumerate(runs[0]["normalization"]["rules"], start=1)]
    return "\n".join(lines) + "\n"


def _error_analysis(runs: Sequence[dict[str, Any]]) -> list[str]:
    lines = ["", f"## 혼동표 ({PRIMARY}: 정답 도구 → 예측 도구, 건수)", ""]
    for r in runs:
        confusion = r["metrics"][PRIMARY].get("confusion")
        lines += [f"**{r['label']} · {r['dataset']['name']}**", ""]
        if confusion is None:
            lines += [_NEEDS_RESCORE, ""]
            continue
        lines += ["| 정답 | n | 정답과 같음 | 예측 분포 |", "|---|---|---|---|"]
        for expected, predicted in confusion.items():
            n = sum(predicted.values())
            spread = " · ".join(f"`{name}` {count}" for name, count in predicted.items())
            lines.append(f"| `{expected}` | {n} | {_pct(predicted.get(expected, 0) / n)} | {spread} |")
        lines.append("")

    lines += [f"## 인자별 오류 ({PRIMARY}: 도구 이름은 맞고 인자가 틀린 문항에서 정규형이 다른 인자, 건수)", ""]
    analysed = [r for r in runs if "by_argument" in r["metrics"][PRIMARY]]
    if analysed:
        by_arg = [r["metrics"][PRIMARY]["by_argument"] for r in analysed]
        lines += _header(analysed)
        lines.append(_row("대상 문항", [str(b["samples"]) for b in by_arg]))
        for arg in sorted({a for b in by_arg for a in b["counts"]}):
            lines.append(_row(f"`{arg}`", [str(b["counts"].get(arg, 0)) for b in by_arg]))
    if len(analysed) < len(runs):
        lines.append(f"- {', '.join(r['label'] for r in runs if r not in analysed)}: {_NEEDS_RESCORE}")

    lines += ["", f"## `{MISSED_REASON}` 정답인데 거부하지 않은 문항 ({PRIMARY})", ""]
    for r in runs:
        missed = r["metrics"][PRIMARY]["by_refuse_reason"][MISSED_REASON].get("missed")
        title = f"**{r['label']} · {r['dataset']['name']}**"
        if missed is None:
            lines += [f"{title} {_NEEDS_RESCORE}", ""]
            continue
        lines += [f"{title} {len(missed)}건", ""]
        samples = {s["index"]: s for s in r["samples"]}
        for index in missed:
            sample = samples[index]
            calls = [c for c in sample["predicted"] if sample["parse_source"] in CRITERIA[PRIMARY]]
            shown = ", ".join(f"{c['name']}({_args(c['arguments'])})" for c in calls) or "호출 없음"
            lines.append(f"- #{index} {sample['question']} → {shown}")
        lines.append("")
    return lines


def _args(arguments: dict[str, Any]) -> str:
    return ", ".join(f"{k}={v}" for k, v in arguments.items())
