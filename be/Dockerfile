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
# 운영보고서 PDF(WeasyPrint): pango·harfbuzz와 글꼴. 본문 글꼴은 화면(fe pretendard-gov)과 같은 Pretendard GOV.
# Pretendard는 apt에 없어 공식 저장소 태그의 TTF를 체크섬으로 고정해 받는다(OFL). OTF(CFF)는 MuPDF 계열 뷰어에서 글자가 빠진다. 나눔고딕·DejaVu는 대체 글꼴
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-nanum fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
ARG PRETENDARD_URL=https://raw.githubusercontent.com/orioncactus/pretendard/v1.3.9/packages/pretendard-gov/dist/public/static/alternative
ADD --chmod=644 --checksum=sha256:b288cb28b28b7763c8264cc3cf477e09fc9c4a29d7bf29f63580871ef3c89e06 ${PRETENDARD_URL}/PretendardGOV-Regular.ttf /usr/share/fonts/truetype/pretendard-gov/
ADD --chmod=644 --checksum=sha256:6a448170a076ea52a947f34e87900f8a47807fef05a7c2fdcb424946e8846a9e ${PRETENDARD_URL}/PretendardGOV-Medium.ttf /usr/share/fonts/truetype/pretendard-gov/
ADD --chmod=644 --checksum=sha256:a9e9eb4a737524f08ee444c455dd55c9bda547e150ffd855cbddfd7bc20dbbe5 ${PRETENDARD_URL}/PretendardGOV-SemiBold.ttf /usr/share/fonts/truetype/pretendard-gov/
ADD --chmod=644 --checksum=sha256:4a72e78753b42a16308597b597f050ecd1d4baad92cbae8cdf4bcf0d28828da7 ${PRETENDARD_URL}/PretendardGOV-Bold.ttf /usr/share/fonts/truetype/pretendard-gov/
RUN fc-cache -f
COPY pyproject.toml uv.lock .python-version ./
COPY contracts/ contracts/
COPY data/ data/
COPY ai/ ai/
COPY be/ be/
COPY run_batch.py ./
RUN uv sync --locked --no-dev --package watt-be
EXPOSE 8000
CMD ["uvicorn", "watt_be.app:app", "--host", "0.0.0.0", "--port", "8000"]
