"""벤치마크 표본 집계와 out/bench JSON → 마크다운 비교표."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9), "KST")


def percentile(values: list[float], q: float) -> float | None:
    """최근접 순위 백분위(q: 0~100). 값이 없으면 None."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, round(q / 100 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


def _r(value: float | None, digits: int = 3) -> float | None:
    return None if value is None else round(value, digits)


def aggregate(concurrency: int, samples: list, wall_s: float, power_summary: dict) -> dict:
    """한 동시 수준의 Sample 목록 → 집계 dict."""
    ok = [s for s in samples if s.ok]
    ttft = [s.ttft_s for s in ok]
    per_req_tps = [
        (s.output_tokens - 1) / (s.total_s - s.ttft_s) for s in ok if s.output_tokens > 1 and s.total_s > s.ttft_s
    ]
    tokens = sum(s.output_tokens for s in ok)
    throughput = tokens / wall_s if wall_s > 0 else None
    avg_w = power_summary.get("avg_w")
    return {
        "concurrency": concurrency,
        "requests": len(samples),
        "errors": len(samples) - len(ok),
        "error_examples": sorted({s.error for s in samples if not s.ok})[:3],
        "wall_s": _r(wall_s),
        "ttft_p50_s": _r(percentile(ttft, 50)),
        "ttft_p95_s": _r(percentile(ttft, 95)),
        "decode_tps_p50": _r(percentile(per_req_tps, 50), 1),
        "throughput_tps": _r(throughput, 1),
        "requests_per_s": _r(len(ok) / wall_s if wall_s > 0 else None),
        "output_tokens": tokens,
        "power": power_summary,
        "tokens_per_joule": _r(throughput / avg_w if throughput and avg_w else None),
    }


def to_kst(text: str) -> str:
    """측정 시각(오프셋 포함 ISO) → 'YYYY-MM-DD HH:MM KST'. 이전 결과는 UTC(+0000)로 기록돼 있어 여기서 맞춘다.
    오프셋이 없거나 읽을 수 없으면 원문 그대로."""
    try:
        moment = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return str(text)
    if moment.tzinfo is None:
        return str(text)
    return moment.astimezone(KST).strftime("%Y-%m-%d %H:%M KST")


def _cell(value) -> str:
    return "-" if value is None else str(value)


HEADER = (
    "| 대상 | 모델 | 동시 | TTFT p50(s) | TTFT p95(s) | 토큰/초(요청) | 처리량(토큰/초) "
    "| 요청/초 | 오류 | 평균 전력(W) | 토큰/J | 도구 호출 |"
)


def summary_markdown(paths: list[Path]) -> str:
    if not paths:
        return "(결과 JSON 없음)"
    rows = [HEADER, "|" + "---|" * (HEADER.count("|") - 1)]
    idle = []
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        tool = data.get("tool_call") or {}
        tool_cell = "성공" if tool.get("ok") else f"실패({tool.get('error', '')})"
        idle.append(
            f"- {data['label']}: 유휴 전력 {_cell(data.get('idle_power_w'))} W, 측정 {to_kst(data['measured_at'])}"
        )
        for level in data["levels"]:
            cells = [
                data["label"],
                data["model"],
                level["concurrency"],
                level["ttft_p50_s"],
                level["ttft_p95_s"],
                level["decode_tps_p50"],
                level["throughput_tps"],
                level["requests_per_s"],
                f"{level['errors']}/{level['requests']}",
                (level.get("power") or {}).get("avg_w"),
                level.get("tokens_per_joule"),
                tool_cell,
            ]
            rows.append("| " + " | ".join(_cell(c) for c in cells) + " |")
    note = "- 측정 시각은 KST(+09:00)로 바꿔 표시한다(JSON 원문의 오프셋 기준)."
    return "\n".join(rows + [""] + idle + [note])
