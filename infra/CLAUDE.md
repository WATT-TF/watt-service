# infra/ (담당: Infra)

> 권장 모델: Sonnet. 단 `checks/` 규칙(architecture.toml) 변경과 compose 경로 구조 변경은 Opus.

실행 환경·공용 DB·점검 도구. 파이썬 패키지가 아니다.

| 위치 | 내용 |
|---|---|
| `checks/` | 영역 경계(`check_architecture.py` + `architecture.toml`)·저장소 위생(`check_repo.py`). hook·pre-commit·CI 공통 |
| `db/` | DB 초기화(서비스 스키마·계정·권한), 권한 점검 SQL |
| `scripts/` | LLM·임베딩 연결 확인, DB 적재·스모크 스크립트 |

- compose 파일은 제출 요건이라 루트 `docker-compose.yml`. 경로 3개: 채점(profile 없음, DB 없음) · 확장(`app`) · 보조(`work`·`tools`).
- 이미지는 digest로 고정한다(arm64·amd64 공용 index digest).
- 규칙(`architecture.toml`)을 바꾸면 전원 영향이므로 PR에 이유를 적는다.

## 작업 절차

**compose 서비스 추가**: 이미지는 digest 고정 → 해당 영역 Dockerfile(빌드 컨텍스트 규칙 유지) → `docker-compose.yml`에 profile 지정(채점 `agent`에는 의존성 추가 금지) → `make config` → CI 이미지 빌드 잡 추가.

**공용 DB 적재(데이터와 함께)**: `make db-init` → `db-prepare` → `db-grants` → `db-load` → `smoke` → 계약 테스트 → 사람 검토 후 REVIEWED → `activate.sql`. 실행 기록(load_id)은 PR·디스코드에 남긴다.

**평가자 절차 리허설(10/30·11/03 전)**: 새 클론 → `uv sync` → `data/provided` 배치 → `run_batch.py` 1건 → `make compose-one` → 공개 20건 응답시간 측정.
