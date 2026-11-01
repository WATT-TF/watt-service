# syntax=docker/dockerfile:1
# 백엔드 이미지(확장 경로, compose profile app). 빌드 컨텍스트: 저장소 루트
FROM python:3.12-slim-bookworm@sha256:6a0e06f5ba0b373d051aabd3fffb9b873f27f9a2a3a14bcbe37dee6f0e3bbc70 AS api
COPY --from=ghcr.io/astral-sh/uv:0.13.5@sha256:32a7bb39b496babbd997b0a39a4d66c126bdaf5661b302bf6f06abda8deca6ff /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH=/opt/venv/bin:$PATH \
    WATT_DATA_DIR=/app/data/provided
WORKDIR /app
# 운영보고서 PDF(WeasyPrint): pango·harfbuzz와 글꼴. 나눔고딕에 없는 기호(▲▼−≈×Σ)는 DejaVu Sans로 대체된다
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-nanum fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock .python-version ./
COPY contracts/ contracts/
COPY data/ data/
COPY ai/ ai/
COPY be/ be/
COPY run_batch.py ./
RUN uv sync --locked --no-dev --package watt-be
EXPOSE 8000
CMD ["uvicorn", "watt_be.app:app", "--host", "0.0.0.0", "--port", "8000"]
