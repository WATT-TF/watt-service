# syntax=docker/dockerfile:1
# KURE-v1 임베딩 서버(B안). CPU 전용 torch + sentence-transformers.
# 모델 파일은 이미지에 넣지 않고 /models/KURE-v1에 읽기 전용으로 마운트한다(docker-compose.yml).
FROM python:3.12-slim-bookworm@sha256:6a0e06f5ba0b373d051aabd3fffb9b873f27f9a2a3a14bcbe37dee6f0e3bbc70
COPY --from=ghcr.io/astral-sh/uv:0.13.5@sha256:32a7bb39b496babbd997b0a39a4d66c126bdaf5661b302bf6f06abda8deca6ff /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH
WORKDIR /app
COPY requirements.txt ./
# torch는 CPU 인덱스에서(기본 PyPI판은 GPU 라이브러리로 수 GB). 나머지는 고정 목록을 --no-deps로 그대로 설치
RUN uv venv /opt/venv \
 && uv pip install --no-cache --no-deps --index-url https://download.pytorch.org/whl/cpu "torch==2.14.1+cpu" \
 && uv pip install --no-cache --no-deps -r requirements.txt \
 && uv pip check \
 && python -c "import torch; assert torch.version.cuda is None, torch.version.cuda"
COPY server.py ./
# 실행 중 외부 접속 금지: 다운로드 시도는 오류가 된다
ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    HF_HOME=/tmp/hf
USER 65532:65532
EXPOSE 8080
CMD ["python", "/app/server.py"]
