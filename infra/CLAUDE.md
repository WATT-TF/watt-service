# infra/ (담당: Infra)

실행 환경·공용 DB·점검 도구. 파이썬 패키지가 아니다.

| 위치 | 내용 |
|---|---|
| `checks/` | 영역 경계(`check_architecture.py` + `architecture.toml`)·저장소 위생(`check_repo.py`). hook·pre-commit·CI 공통 |
| `db/` | DB 초기화(서비스 스키마·계정·권한), 권한 점검 SQL |
| `scripts/` | LLM·임베딩 연결 확인, DB 적재·스모크 스크립트 |

- compose 파일은 제출 요건이라 루트 `docker-compose.yml`. 경로 3개: 채점(profile 없음, DB 없음) · 확장(`app`) · 보조(`work`·`tools`).
- 이미지는 digest로 고정한다(arm64·amd64 공용 index digest).
- 규칙(`architecture.toml`)을 바꾸면 전원 영향이므로 PR에 이유를 적는다.
