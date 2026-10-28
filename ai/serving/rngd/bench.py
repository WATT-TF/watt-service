"""OpenAI 호환 LLM 서버 지연·처리량 벤치마크 (GPU Ollama · NPU furiosa-llm 공용).

확장 경로 도구다. 채점 경로(watt_ai.core)와 무관하고 표준 라이브러리만 쓴다.
대상은 환경변수로만 바꾼다(주소·모델을 코드에 쓰지 않는다):
  BENCH_BASE_URL   (비우면 EXT_LLM_BASE_URL)   예: .../v1
  BENCH_MODEL      (비우면 EXT_LLM_MODEL)
  BENCH_API_KEY    (비우면 EXT_LLM_API_KEY. 채점 키 LLM_API_KEY는 쓰지 않는다)
  BENCH_LABEL      결과 이름(예: gpu-ollama-8b, npu-8b-dp4). 비우면 모델명
  BENCH_DEVICE     npu | gpu | none  전력 기본 명령 선택
  BENCH_POWER_CMD  전력 명령 직접 지정(선택), BENCH_POWER_MATCH 줄 필터 정규식(선택)
  BENCH_EXTRA_BODY 요청에 덧붙일 JSON(예: thinking 끄기 '{"chat_template_kwargs":{"enable_thinking":false}}')

측정: 동시 요청 수준마다 스트리밍으로 TTFT·요청별 토큰/초·전체 처리량, 구간 전력,
그리고 도구 호출 1건(tool_calls 이름·인자 확인) 성공 여부. 결과는 out/bench/<label>-<시각>.json(시각은 KST).
첫 동시 수준의 요청이 전부 실패하면(서버 꺼짐·주소 오류) 결과 파일을 남기지 않고 종료 코드 2로 끝낸다.
  python ai/serving/rngd/bench.py --concurrency 1,4,8,16
  python ai/serving/rngd/bench.py --summary            # out/bench/*.json → 마크다운 비교표
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import power  # noqa: E402
import report  # noqa: E402

REQUEST_ERRORS = (urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError)

# 합성 프롬프트(공개 질문 원문 아님). 출력 길이를 비슷하게 맞추려고 서술형으로 둔다.
PROMPTS = [
    "태양광 발전소 운영 일지에 매일 기록하면 좋은 항목을 다섯 가지 설명하세요.",
    "일사량과 모듈 온도가 발전 효율에 주는 영향을 짧은 문단으로 설명하세요.",
    "전력 도매가격이 시간대별로 달라지는 이유를 현업 담당자에게 설명하듯 쓰세요.",
    "발전량 데이터에 결측이 생겼을 때 보고서에 밝혀야 할 내용을 정리하세요.",
]

TOOL = {
    "type": "function",
    "function": {
        "name": "lookup_daily_total",
        "description": "설비 하나의 하루 합계 발전량을 조회한다.",
        "parameters": {
            "type": "object",
            "properties": {
                "site": {"type": "string", "description": "설비 이름"},
                "date": {"type": "string", "description": "YYYY-MM-DD"},
            },
            "required": ["site", "date"],
        },
    },
}
TOOL_PROMPT = "가상설비A의 2024-05-01 하루 합계 발전량을 조회해 줘."


class AllFailedError(RuntimeError):
    """첫 동시 수준의 요청이 전부 실패했다. 이런 결과는 비교표에 섞이면 안 된다."""


@dataclass(frozen=True)
class Target:
    base_url: str
    model: str
    api_key: str
    label: str
    device: str
    extra_body: dict


@dataclass
class Sample:
    ok: bool
    ttft_s: float | None = None
    total_s: float | None = None
    output_tokens: int = 0
    error: str = ""


def _env(name: str, fallback: str = "") -> str:
    return (os.environ.get(name, "").strip()) or (os.environ.get(fallback, "").strip() if fallback else "")


def load_target() -> Target:
    base = _env("BENCH_BASE_URL", "EXT_LLM_BASE_URL").rstrip("/")
    model = _env("BENCH_MODEL", "EXT_LLM_MODEL")
    if not base or not model:
        raise SystemExit("BENCH_BASE_URL·BENCH_MODEL(또는 EXT_LLM_*)이 비어 있습니다")
    extra = _env("BENCH_EXTRA_BODY")
    return Target(
        base_url=base,
        model=model,
        api_key=_env("BENCH_API_KEY", "EXT_LLM_API_KEY"),
        label=_env("BENCH_LABEL") or model.replace("/", "_"),
        device=_env("BENCH_DEVICE") or "none",
        extra_body=json.loads(extra) if extra else {},
    )


def _open(target: Target, payload: dict, timeout: float):
    req = urllib.request.Request(
        f"{target.base_url}/chat/completions",
        data=json.dumps({**payload, **target.extra_body}).encode("utf-8"),
        method="POST",
    )
    req.add_header("Content-Type", "application/json")
    if target.api_key:
        req.add_header("Authorization", f"Bearer {target.api_key}")
    return urllib.request.urlopen(req, timeout=timeout)


def parse_sse_line(line: bytes) -> dict | None:
    """`data: {...}` 한 줄 → dict. 빈 줄·[DONE]·그 밖은 None."""
    text = line.decode("utf-8", errors="replace").strip()
    if not text.startswith("data:"):
        return None
    body = text[5:].strip()
    if not body or body == "[DONE]":
        return None
    return json.loads(body)


def stream_once(target: Target, prompt: str, max_tokens: int, timeout: float) -> Sample:
    payload = {
        "model": target.model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    started = time.monotonic()
    first: float | None = None
    chunks = 0
    usage_tokens: int | None = None
    try:
        with _open(target, payload, timeout) as resp:
            for line in resp:
                event = parse_sse_line(line)
                if event is None:
                    continue
                if event.get("usage"):
                    usage_tokens = event["usage"].get("completion_tokens")
                for choice in event.get("choices") or []:
                    delta = choice.get("delta") or {}
                    if delta.get("content") or delta.get("reasoning_content") or delta.get("reasoning"):
                        chunks += 1
                        if first is None:
                            first = time.monotonic()
    except REQUEST_ERRORS as exc:
        return Sample(ok=False, error=f"{type(exc).__name__}: {exc}"[:200])
    ended = time.monotonic()
    if first is None:
        return Sample(ok=False, total_s=ended - started, error="출력 토큰 없음")
    return Sample(
        ok=True,
        ttft_s=first - started,
        total_s=ended - started,
        output_tokens=usage_tokens if usage_tokens is not None else chunks,  # usage 미지원 서버는 청크 수
    )


def tool_call_once(target: Target, timeout: float) -> dict:
    payload = {
        "model": target.model,
        "messages": [{"role": "user", "content": TOOL_PROMPT}],
        "tools": [TOOL],
        "temperature": 0,
        "max_tokens": 512,
    }
    started = time.monotonic()
    try:
        with _open(target, payload, timeout) as resp:
            message = json.loads(resp.read().decode("utf-8"))["choices"][0]["message"]
    except REQUEST_ERRORS as exc:
        return {"ok": False, "latency_s": None, "error": f"{type(exc).__name__}: {exc}"[:200]}
    return {"latency_s": round(time.monotonic() - started, 3), **judge_tool_call(message)}


def judge_tool_call(message: dict) -> dict:
    """응답 message → 도구 이름·필수 인자가 맞는지."""
    calls = message.get("tool_calls") or []
    if not calls:
        return {"ok": False, "error": "tool_calls 없음", "content": (message.get("content") or "")[:200]}
    fn = calls[0].get("function") or {}
    try:
        args = json.loads(fn.get("arguments") or "{}")
    except ValueError:
        return {"ok": False, "error": "arguments JSON 아님", "arguments": fn.get("arguments")}
    required = TOOL["function"]["parameters"]["required"]
    ok = fn.get("name") == TOOL["function"]["name"] and all(args.get(k) for k in required)
    return {"ok": ok, "name": fn.get("name"), "arguments": args, "error": "" if ok else "이름·인자 불일치"}


def run_level(target: Target, sampler_cmd, match: str, concurrency: int, requests: int, args) -> dict:
    prompts = [PROMPTS[i % len(PROMPTS)] for i in range(requests)]
    with power.PowerSampler(sampler_cmd, match) as sampler, ThreadPoolExecutor(concurrency) as pool:
        started = time.monotonic()
        samples = list(pool.map(lambda p: stream_once(target, p, args.max_tokens, args.timeout), prompts))
        wall = time.monotonic() - started
    return report.aggregate(concurrency, samples, wall, sampler.summary())


def run(args) -> Path:
    target = load_target()
    cmd = power.resolve_command(target.device, _env("BENCH_POWER_CMD"))
    match = _env("BENCH_POWER_MATCH")
    print(f"[{target.label}] {target.model} 전력 명령: {' '.join(cmd) if cmd else '없음(미기록)'}", file=sys.stderr)
    idle = power.idle_watts(cmd, match)
    for _ in range(args.warmup):
        stream_once(target, PROMPTS[0], args.max_tokens, args.timeout)  # 적재·컴파일 시간을 측정에서 뺀다
    measured_at = datetime.now(report.KST)
    levels = []
    for c in args.concurrency:
        level = run_level(target, cmd, match, c, args.requests or max(8, 2 * c), args)
        print(json.dumps(level, ensure_ascii=False), file=sys.stderr)
        if not levels and level["errors"] == level["requests"]:
            raise AllFailedError(f"동시 {c}: {level['requests']}건 전부 실패 {level['error_examples']}")
        levels.append(level)
    result = {
        "label": target.label,
        "model": target.model,
        "device": target.device,
        "measured_at": measured_at.isoformat(timespec="seconds"),
        "settings": {
            "max_tokens": args.max_tokens,
            "warmup": args.warmup,
            "extra_body": target.extra_body,
            "power_cmd": cmd,
            "power_match": match,
        },
        "idle_power_w": idle,
        "tool_call": tool_call_once(target, args.timeout),
        "levels": levels,
    }
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{target.label}-{measured_at.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _levels(text: str) -> list[int]:
    return [int(x) for x in text.split(",") if x.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--concurrency", type=_levels, default=[1, 4, 8, 16], help="예: 1,4,8,16")
    parser.add_argument("--requests", type=int, default=0, help="수준별 요청 수(0이면 max(8, 2×동시))")
    parser.add_argument("--max-tokens", type=int, default=256)
    parser.add_argument("--warmup", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--out", default="out/bench")
    parser.add_argument("--summary", action="store_true", help="--out 폴더의 JSON을 마크다운 표로 출력")
    args = parser.parse_args(argv)
    if args.summary:
        print(report.summary_markdown(sorted(Path(args.out).glob("*.json"))))
        return 0
    try:
        print(run(args))
    except AllFailedError as exc:
        print(f"BENCH_FAILED: {exc} — 결과 파일을 남기지 않음", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
