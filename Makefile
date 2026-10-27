# WATT? 공통 명령. 자세한 규칙은 CLAUDE.md.
#   make check      PR 전 필수: 경계·위생 검사 + ruff + pytest
#   make public     공개 20건 실행 (제공 원본 필요)
# GNU Make 3.81(macOS 기본)에서도 동작하도록 기본 기능만 쓴다.

UV ?= uv
PY := $(UV) run python
STAMP := $(shell date +%Y%m%dT%H%M%S)

.PHONY: help sync sync-all check lint format test public verify-data agent-build compose-one

help:
	@echo "make sync         채점 경로만 설치 (평가자 환경과 같음)"
	@echo "make sync-all     전체 개발 환경 설치 (모든 패키지 + dev)"
	@echo "make check        경계·위생 검사 + ruff + pytest  ← PR 전 필수"
	@echo "make format       ruff format + 자동 수정"
	@echo "make test         pytest 전체 (원본 없으면 needs_data 건너뜀)"
	@echo "make verify-data  제공 원본 위치·해시 확인"
	@echo "make public       공개 20건 실행 → out/public-<시각>.json"
	@echo "make agent-build  채점 이미지 빌드"
	@echo "make compose-one  채점 컨테이너로 공개 질문 1건 실행 (N=몇 번째 줄, 기본 1)"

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

COMPOSE ?= docker compose
N ?= 1
ONE_DIR := out/compose-one

agent-build:
	$(COMPOSE) build agent

# 평가자 명령 형식(/eval/in → /eval/out)을 재현한다. 특정 문항 ID를 적지 않고 N번째 줄을 쓴다.
compose-one: agent-build
	@rm -rf "$(ONE_DIR)" && mkdir -p "$(ONE_DIR)/in" "$(ONE_DIR)/out"
	@$(PY) -c "from watt_data.paths import public_questions_path as p; print(p().read_text(encoding='utf-8').splitlines()[$(N)-1])" > "$(ONE_DIR)/in/q.jsonl"
	$(COMPOSE) run --rm --no-deps --user "$$(id -u):$$(id -g)" \
		-v "$(CURDIR)/$(ONE_DIR)/in:/eval/in:ro" -v "$(CURDIR)/$(ONE_DIR)/out:/eval/out" \
		agent python run_batch.py --input /eval/in/q.jsonl --output /eval/out
	@ls "$(ONE_DIR)/out"/*.json >/dev/null && echo "compose-one OK: $$(ls $(ONE_DIR)/out/*.json)"
