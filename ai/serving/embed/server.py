"""KURE-v1 임베딩 서버 (CPU, sentence-transformers).

- POST /v1/embeddings  OpenAI 호환. {"input": "문장" | ["문장", ...]} → 1024차원, 정규화된 벡터
- GET  /health         모델을 불러온 뒤에만 200

모델은 EMBED_MODEL_PATH의 로컬 폴더에서만 읽는다(HF_HUB_OFFLINE=1). 모델 ID를 코드에 쓰지 않는다.
표준 라이브러리 HTTP 서버를 쓰고, 추론은 잠금으로 한 번에 하나씩 실행한다.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import torch
from sentence_transformers import SentenceTransformer

MODEL_PATH = os.environ.get("EMBED_MODEL_PATH", "")
MODEL_NAME = os.environ.get("EMBED_MODEL", "")
PORT = int(os.environ.get("EMBED_PORT") or 8080)
MAX_INPUTS = int(os.environ.get("EMBED_MAX_INPUTS") or 256)
MAX_BODY_BYTES = int(os.environ.get("EMBED_MAX_BODY_BYTES") or 4 * 1024 * 1024)
THREADS = int(os.environ.get("EMBED_THREADS") or 0)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("embed")

if not MODEL_PATH or not os.path.isdir(MODEL_PATH):
    log.error("EMBED_MODEL_PATH가 없거나 폴더가 아닙니다: %r", MODEL_PATH)
    sys.exit(1)
if THREADS > 0:
    torch.set_num_threads(THREADS)

started = time.monotonic()
model = SentenceTransformer(MODEL_PATH, device="cpu", local_files_only=True)
DIM = model.get_sentence_embedding_dimension()
lock = threading.Lock()
log.info(
    "model loaded: %s dim=%s threads=%s %.1fs",
    MODEL_NAME or MODEL_PATH,
    DIM,
    torch.get_num_threads(),
    time.monotonic() - started,
)


def _error(message: str) -> dict:
    return {"error": {"message": message, "type": "invalid_request_error"}}


class Handler(BaseHTTPRequestHandler):
    server_version = "watt-embed"

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args) -> None:  # 요청 본문은 남기지 않는다
        log.info("%s %s", self.address_string(), fmt % args)

    def do_GET(self) -> None:
        if self.path != "/health":
            self._send(404, _error("not found"))
            return
        self._send(
            200, {"status": "ok", "model": MODEL_NAME, "dim": DIM, "device": "cpu", "threads": torch.get_num_threads()}
        )

    def do_POST(self) -> None:
        if self.path != "/v1/embeddings":
            self._send(404, _error("not found"))
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY_BYTES:
            self._send(413 if length > MAX_BODY_BYTES else 400, _error("invalid body size"))
            return
        try:
            request = json.loads(self.rfile.read(length).decode("utf-8"))
            texts = request["input"]
        except (ValueError, KeyError, TypeError):
            self._send(400, _error("body must be JSON with 'input'"))
            return
        if isinstance(texts, str):
            texts = [texts]
        if (
            not isinstance(texts, list)
            or not texts
            or len(texts) > MAX_INPUTS
            or not all(isinstance(t, str) and t for t in texts)
        ):
            self._send(400, _error(f"'input' must be a non-empty string or 1..{MAX_INPUTS} non-empty strings"))
            return

        with lock:
            vectors = model.encode(texts, normalize_embeddings=True, convert_to_numpy=True)
            tokens = sum(len(ids) for ids in model.tokenizer(texts)["input_ids"])
        self._send(
            200,
            {
                "object": "list",
                "data": [{"object": "embedding", "index": i, "embedding": v.tolist()} for i, v in enumerate(vectors)],
                "model": MODEL_NAME,
                "usage": {"prompt_tokens": tokens, "total_tokens": tokens},
            },
        )


if __name__ == "__main__":
    log.info("listening on :%s", PORT)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
