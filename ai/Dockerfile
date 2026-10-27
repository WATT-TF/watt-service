# syntax=docker/dockerfile:1
# 채점 이미지. 빌드 컨텍스트는 저장소 루트다: docker compose build agent
# 외부 이미지는 멀티 아키텍처 index digest로 고정한다(맥 arm64·WSL amd64 공용).
FROM python:3.12-slim-bookworm@sha256:6a0e06f5ba0b373d051aabd3fffb9b873f27f9a2a3a14bcbe37dee6f0e3bbc70 AS base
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

# 채점 경로: 루트 프로젝트(= watt-ai → watt-data → watt-contracts)만 설치. DB·벡터·웹 라이브러리 없음.
# 제공 데이터는 이미지에 넣지 않고 실행할 때 /app/data/provided 로 읽기 전용 마운트한다.
# ENTRYPOINT·HEALTHCHECK 없음: 평가자가 `python run_batch.py ...` 로 직접 실행한다.
FROM base AS grading
COPY pyproject.toml uv.lock .python-version ./
COPY contracts/ contracts/
COPY data/ data/
COPY ai/ ai/
# workspace 멤버 정의만 필요(설치하지 않음)
COPY be/pyproject.toml be/pyproject.toml
COPY run_batch.py ./
RUN uv sync --locked --no-dev
