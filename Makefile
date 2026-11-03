# WATT? 공통 명령. 자세한 규칙은 CLAUDE.md.
#   make check      PR 전 필수: 경계·위생 검사 + ruff + pytest
#   make public     공개 20건 실행 (제공 원본 필요)
#   make up         확장 경로 서비스(api·web·postgres·minio) 기동  ← 인프라
#   make db-init → db-prepare → db-grants → db-load → smoke  ← 공용 DB 적재(데이터)
# GNU Make 3.81(macOS 기본)에서도 동작하도록 기본 기능만 쓴다.

UV ?= uv
PY := $(UV) run python
STAMP := $(shell date +%Y%m%dT%H%M%S)
# 채점 결과 경로 접두어(.json·.md가 붙는다). 같은 초에 다시 돌리면 이름이 겹치므로 바꿔 쓸 수 있게 둔다
SCORE_OUT ?= out/score-$(STAMP)

.PHONY: help sync sync-all check lint format test public score verify-data agent-build compose-one \
	config up up-all down db-up db-init db-app-schema user-add user-disable db-psql db-prepare db-grants db-replay-init db-load db-verify smoke \
	storage-init storage-check embed-build embed-up embed-check llm-check ext-check report-backfill

help:
	@echo "make sync         채점 경로만 설치 (평가자 환경과 같음)"
	@echo "make sync-all     전체 개발 환경 설치 (모든 패키지 + dev)"
	@echo "make check        경계·위생 검사 + ruff + pytest  ← PR 전 필수"
	@echo "make format       ruff format + 자동 수정"
	@echo "make test         pytest 전체 (원본 없으면 needs_data 건너뜀)"
	@echo "make verify-data  제공 원본 위치·해시 확인"
	@echo "make public       공개 20건 실행 → out/public-<시각>.json"
	@echo "make score        실행 리포트 채점(내부 진단) REPORTS=\"out/public-a.json …\" → out/score-<시각>.json·.md (SCORE_OUT=접두어)"
	@echo "make agent-build  채점 이미지 빌드"
	@echo "make compose-one  채점 컨테이너로 공개 질문 1건 실행 (N=몇 번째 줄, 기본 1)"
	@echo "── 인프라 (docker compose) ──"
	@echo "make config       compose 설정 검사 (모든 profile)"
	@echo "make up / down    확장 경로 서비스(api·web·postgres·minio) 기동·중지 (+ 버킷 준비)"
	@echo "make up-all       통합 서버용: 위 + embed (KURE-v1 모델 폴더 EMBED_MODEL_DIR 필요)"
	@echo "make db-init      서비스 스키마(app·rag·lg)·계정 3개·권한 생성 (반복 실행 안전)"
	@echo "make db-app-schema 사용자·질의 이력·문서 표(app.users·app.qa_history·app.documents) 생성 (db-init 뒤, 반복 실행 안전)"
	@echo "make user-add LOGIN=… NAME=… [TEAM=…]  로그인 사용자 추가·비밀번호 변경(비밀번호 입력, app.users)"
	@echo "make user-disable LOGIN=…  사용자 막기(active=false, 기존 로그인 끊김)"
	@echo "make db-psql      관리자(watt)로 대상 DB 접속"
	@echo "make db-prepare   데이터 스키마 4개를 watt_loader 소유로 준비"
	@echo "make db-grants    권한 점검 → watt_app·watt_readonly 에 데이터 읽기 권한 → 권한 점검"
	@echo "make db-replay-init 리플레이 계정 watt_replay·빈 replay 스키마 (WATT_REPLAY_MODE=on 일 때만, db-init 과 따로)"
	@echo "make db-load      제공 원본(WATT_DATA_DIR)으로 ETL → 적재 → 판정. 기록은 out/db-load/<시각>/"
	@echo "make db-verify    적재 판정만 (LOAD_ID=…, 없으면 최근 적재)"
	@echo "make smoke        권한 점검 + 판정 + 읽기 가능·쓰기 차단 확인"
	@echo "make storage-init MinIO 버킷(docs·reports·raw) 생성·버전 관리"
	@echo "make embed-up     임베딩 서비스 기동 · make embed-check 확인"
	@echo "make llm-check    컨테이너에서 도커 밖 Ollama 연결 확인"
	@echo "make ext-check    api 의 DB·확장 LLM 연결 점검 (/api/health/deps, make up 뒤)"
	@echo "make report-backfill 운영보고서 자동 생성(주간, api 컨테이너 안). ARGS=--dry-run 이면 만들 주만 보여 줌"

sync:
	$(UV) sync

sync-all:
	$(UV) sync --all-packages

check:
	$(PY) infra/checks/check_repo.py
	$(PY) infra/checks/check_phases.py
	$(PY) infra/checks/check_architecture.py
	$(UV) run ruff check .
	$(UV) run ruff format --check .
	$(UV) run pytest
	$(PY) -m unittest discover -s data/db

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

# 에이전트를 다시 돌리지 않고 리포트만 팀 기대값(ai/eval_expected)과 대조한다. 공식 점수가 아니다.
score:
	@test -n "$(REPORTS)" || { echo 'REPORTS="out/public-a.json out/public-b.json" 를 지정하세요' >&2; exit 2; }
	$(PY) -m watt_ai.eval.score --reports $(REPORTS) --out "$(SCORE_OUT)"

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

# ── 인프라 (docker compose) ─────────────────────────────────────────────────
APP_SERVICES := postgres minio api web
WORK_SERVICES := embed
STORAGE_BUCKETS := docs reports raw
MC := $(COMPOSE) run --rm --no-deps -T minio-mc
PSQL_ADMIN := $(COMPOSE) run --rm --no-deps -T db-tool sh -c 'PGPASSWORD=$$(printenv POSTGRES_PASSWORD) exec psql -X -q -v ON_ERROR_STOP=1 -U watt "$$@"' psql
# 제공 원본 폴더: make 인자 > .env 의 WATT_DATA_DIR > data/provided
WATT_DATA_DIR ?= $(or $(shell sed -n 's/^WATT_DATA_DIR=//p' .env 2>/dev/null),$(CURDIR)/data/provided)
LOAD_ROOT := out/db-load
LOAD_DIR ?= $(LOAD_ROOT)/$(shell date -u +%Y%m%dT%H%M%SZ)

config:
	$(COMPOSE) --profile app --profile work --profile tools config --quiet

up:
	$(COMPOSE) --profile app up -d --wait $(APP_SERVICES)
	$(MAKE) storage-init

up-all:
	$(COMPOSE) --profile app --profile work up -d --wait $(APP_SERVICES) $(WORK_SERVICES)
	$(MAKE) storage-init

down:
	$(COMPOSE) --profile app --profile work down

db-up:
	$(COMPOSE) --profile app up -d --wait postgres

db-init: db-up
	$(COMPOSE) run --rm --no-deps db-init

db-app-schema: db-up
	$(PSQL_ADMIN) -f /work/infra/db/app_schema.sql

user-add: db-up
	COMPOSE="$(COMPOSE)" bash infra/scripts/user_admin.sh add "$(LOGIN)" "$(NAME)" "$(TEAM)"

user-disable: db-up
	COMPOSE="$(COMPOSE)" bash infra/scripts/user_admin.sh disable "$(LOGIN)"

db-psql:
	$(COMPOSE) --profile app exec postgres sh -c 'exec psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

$(LOAD_ROOT):
	@mkdir -p $@

db-prepare: db-up | $(LOAD_ROOT)
	$(PSQL_ADMIN) -v loader_role=watt_loader -f /work/data/db/admin/prepare_data_schemas.sql

db-grants: db-up | $(LOAD_ROOT)
	$(PSQL_ADMIN) -f /work/infra/db/db_privilege_check.sql
	$(PSQL_ADMIN) -v loader_role=watt_loader -v app_role=watt_app -v readonly_role=watt_readonly -f /work/data/db/admin/grant_data_read.sql
	$(PSQL_ADMIN) -f /work/infra/db/db_privilege_check.sql

db-replay-init: db-up | $(LOAD_ROOT)
	$(PSQL_ADMIN) -f /work/infra/db/replay_init.sql

db-load: db-up | $(LOAD_ROOT)
	COMPOSE="$(COMPOSE)" bash infra/scripts/db_load.sh "$(WATT_DATA_DIR)" "$(LOAD_DIR)"

db-verify: db-up | $(LOAD_ROOT)
	$(PY) infra/scripts/db_verify_gate.py --compose "$(COMPOSE)" $(if $(LOAD_ID),--load-id "$(LOAD_ID)",--latest)

smoke: db-up | $(LOAD_ROOT)
	COMPOSE="$(COMPOSE)" bash infra/scripts/db_smoke.sh $(LOAD_ID)

storage-init:
	$(COMPOSE) --profile app up -d --wait minio
	$(MC) mb --ignore-existing $(addprefix watt/,$(STORAGE_BUCKETS))
	@for b in $(STORAGE_BUCKETS); do $(MC) version enable watt/$$b || exit 1; done

storage-check:
	@for b in $(STORAGE_BUCKETS); do \
		if $(MC) version info watt/$$b 2>/dev/null | grep -q 'versioning is enabled'; then echo "$$b: 버전 관리 켜짐"; \
		else echo "STORAGE_CHECK_FAILED: $$b 버킷이 없거나 버전 관리가 꺼져 있음"; exit 1; fi; \
	done
	@echo STORAGE_CHECK_OK

embed-build:
	$(COMPOSE) --profile work build embed

embed-up:
	$(COMPOSE) --profile work up -d --wait embed

embed-check: agent-build embed-up
	$(COMPOSE) run --rm --no-deps embed-check

llm-check: agent-build
	$(COMPOSE) run --rm --no-deps llm-check

ext-check:
	$(COMPOSE) --profile app exec -T api python -c "import json, urllib.request; \
	r = json.load(urllib.request.urlopen('http://localhost:8000/api/health/deps', timeout=10)); \
	print(json.dumps(r, ensure_ascii=False, indent=2)); raise SystemExit(r['status'] != 'ok')"

# 운영보고서 자동 생성(주간). 떠 있는 api 컨테이너 안에서 그 설정(DB·WATT_REPLAY_MODE)으로 돈다. 다시 돌려도 중복은 건너뜀
report-backfill:
	$(COMPOSE) --profile app exec -T api python -m watt_be.report_backfill $(ARGS)

# ── 개발 서버 ────────────────────────────────────────────────────────────────
.PHONY: api web openapi
# 호스트 개발 서버도 compose api 와 같이 확장 값(EXT_LLM_*)을 LLM_* 로 넘긴다. 잠정 기본값은 x-ext-llm-env 와 같게 둔다
api:
	EXT_LLM_BASE_URL=$${EXT_LLM_BASE_URL:-http://localhost:11434/v1} EXT_LLM_MODEL=$${EXT_LLM_MODEL:-qwen3.5:9b}; \
	LLM_BASE_URL=$$EXT_LLM_BASE_URL LLM_MODEL=$$EXT_LLM_MODEL LLM_API_KEY=$${EXT_LLM_API_KEY:-ollama} \
	LLM_COMPOSER_MODEL=$${EXT_LLM_COMPOSER_MODEL:-} \
	EXT_LLM_BASE_URL=$$EXT_LLM_BASE_URL EXT_LLM_MODEL=$$EXT_LLM_MODEL \
	$(UV) run --package watt-be uvicorn watt_be.app:app --reload

web:
	npm --prefix fe run dev

openapi:
	$(UV) run --package watt-be python -m watt_be.export_openapi
