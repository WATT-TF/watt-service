# WATT? 공통 명령. 자세한 규칙은 CLAUDE.md.
#   make check      PR 전 필수: 경계·위생 검사 + ruff + pytest
#   make public     공개 20건 실행 (제공 원본 필요)
# GNU Make 3.81(macOS 기본)에서도 동작하도록 기본 기능만 쓴다.

UV ?= uv
PY := $(UV) run python
STAMP := $(shell date +%Y%m%dT%H%M%S)

.PHONY: help sync sync-all check lint format test test-data public verify-data

help:
	@echo "make sync         채점 경로만 설치 (평가자 환경과 같음)"
	@echo "make sync-all     전체 개발 환경 설치 (모든 패키지 + dev)"
	@echo "make check        경계·위생 검사 + ruff + pytest  ← PR 전 필수"
	@echo "make format       ruff format + 자동 수정"
	@echo "make test         pytest 전체 (원본 없으면 needs_data 건너뜀)"
	@echo "make verify-data  제공 원본 위치·해시 확인"
	@echo "make public       공개 20건 실행 → out/public-<시각>.json"

sync:
	$(UV) sync

sync-all:
	$(UV) sync --all-packages

check:
	$(PY) infra/checks/check_repo.py
	$(PY) infra/checks/check_architecture.py
	$(UV) run ruff check .
	$(UV) run ruff format --check .
	$(UV) run pytest

lint:
	$(UV) run ruff check .

format:
	$(UV) run ruff format .
	$(UV) run ruff check --fix .

test:
	$(UV) run pytest

verify-data:
	$(PY) -m watt_data.paths --verify

public:
	$(PY) -m watt_ai.eval.run_public --report out/public-$(STAMP).json
