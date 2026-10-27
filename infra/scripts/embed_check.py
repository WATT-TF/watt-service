"""make embed-check: embed 서비스(KURE-v1) 확인과 지연 측정.

compose 네트워크 안에서 EMBED_BASE_URL(…/v1)로 접속한다.
1) /health 2) 1024차원·정규화 3) 같은 문장 → 같은 벡터 4) 뜻이 가까운 문장이 더 가깝게 나오는지
5) 지연: 질문 1건 반복, 32건 묶음.
"""

from __future__ import annotations

import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.request

EXPECTED_DIM = 1024
SAME_VECTOR_TOL = 1e-6
WARM_RUNS = 20
BATCH_SIZE = 32

QUERY = "2025년 8월 보령 3호기 태양광 발전량 합계"
RELATED = "보령 태양광 설비의 월별 발전량을 합산한 값"
UNRELATED = "점심 메뉴로 김치찌개를 먹었다"


def _call(url: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url, data=data, method="POST" if data else "GET", headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _embed(base: str, texts: list[str]) -> list[list[float]]:
    data = _call(f"{base}/embeddings", {"input": texts})["data"]
    return [d["embedding"] for d in sorted(data, key=lambda d: d["index"])]


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def fail(message: str) -> int:
    print(f"EMBED_CHECK_FAILED: {message}", file=sys.stderr)
    return 1


def main() -> int:
    base = os.environ.get("EMBED_BASE_URL", "").rstrip("/")
    if not base:
        return fail("EMBED_BASE_URL이 비어 있습니다")
    root = base[:-3] if base.endswith("/v1") else base
    try:
        health = _call(f"{root}/health")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return fail(f"/health 실패 ({root}/health): {exc}")
    print(f"health: {health}")

    try:
        first, again = _embed(base, [QUERY]), _embed(base, [QUERY])
        query, related, unrelated = _embed(base, [QUERY, RELATED, UNRELATED])
    except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
        return fail(f"/v1/embeddings 실패: {exc}")

    vec = first[0]
    norm = math.sqrt(_dot(vec, vec))
    diff = max(abs(x - y) for x, y in zip(vec, again[0]))
    batch_diff = max(abs(x - y) for x, y in zip(vec, query))
    sim_related, sim_unrelated = _dot(query, related), _dot(query, unrelated)
    print(f"dim={len(vec)} norm={norm:.6f} same_text_max_diff={diff:.2e} single_vs_batch_max_diff={batch_diff:.2e}")
    print(f"cosine related={sim_related:.4f} unrelated={sim_unrelated:.4f}")
    if len(vec) != EXPECTED_DIM:
        return fail(f"차원이 {EXPECTED_DIM}이 아닙니다: {len(vec)}")
    if abs(norm - 1) > 1e-3:
        return fail(f"정규화되지 않았습니다: norm={norm}")
    if diff > SAME_VECTOR_TOL:
        return fail(f"같은 문장인데 벡터가 다릅니다: {diff}")
    if sim_related <= sim_unrelated:
        return fail("뜻이 가까운 문장이 더 멀게 나왔습니다")

    times = []
    for _ in range(WARM_RUNS):
        t = time.monotonic()
        _embed(base, [QUERY])
        times.append(time.monotonic() - t)
    t = time.monotonic()
    _embed(base, [f"{RELATED} {i}" for i in range(BATCH_SIZE)])
    batch = time.monotonic() - t
    times.sort()
    print(
        f"latency single x{WARM_RUNS}: mean={statistics.mean(times) * 1000:.0f}ms "
        f"p95={times[int(len(times) * 0.95) - 1] * 1000:.0f}ms max={times[-1] * 1000:.0f}ms"
    )
    print(f"latency batch x{BATCH_SIZE}: {batch:.2f}s ({batch / BATCH_SIZE * 1000:.0f}ms/건)")
    print("EMBED_CHECK_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
