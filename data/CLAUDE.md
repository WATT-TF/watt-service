# data/ — watt_data (담당: Data)

제공 데이터를 읽고, 계산하고, 근거를 남기는 영역. **import 가능: `watt_contracts`만.**

## 구조

| 위치 | 채점 경로 | 내용 |
|---|---|---|
| `src/watt_data/paths.py` | O | 제공 파일 위치(`WATT_DATA_DIR`) 해석, 00~04 접두어로 파일 찾기, SHA-256 확인 |
| `src/watt_data/query/` | O | 조회·계산 함수(합계·평균·순위·월별·이용률·정산 추정·기상). 결과 = 값 + 근거(filter·columns·row_count) + caveat |
| `src/watt_data/evidence/` | X | 공공 API 대조 근거표·이상 알림 생성과 조회 (`evidence/results/`가 결과물) |
| `evidence/` | X | 근거 결과물(`results/`, 생성 스크립트로만 갱신)·`README.md`·알림 API 계약 `ALERT_API.md` |
| `db/` | X | 공용 DB 도구: ETL(`etl.py`)·조회(`repository.py`, psycopg)·SQL 스키마·마이그레이션·관리자 스크립트·검증. 단독 스크립트 폴더(unittest) |
| `provided/` | — | 제공 원본을 두는 곳(gitignore). `README.md`·`SHA256SUMS`만 커밋 |

## 규칙

- `query/`는 LLM을 모른다. 질의 문장을 받지 않고 **구조화된 인자(설비·기간·지표·연산)**만 받는다.
- 계산 규칙은 제공 `README_데이터사전.md`를 따른다(포함 기간, 결측·0 처리, 용량 변경, 2025H1 단위 보정, 기상 중복 제거, 정산 추정식).
- 모든 결과에 근거를 붙인다: `source_file`, 사람이 읽을 수 있는 `filter`, 사용한 `columns`, `row_count`.
- caveat은 조건으로 판정한다. 설비 ID·날짜를 특정 질문에 맞춰 하드코딩하지 않는다.
- 제공 파일은 읽기만 한다. 근거 결과물(`evidence/results/`)은 생성 스크립트로만 갱신한다.
- DB 스키마 소유: `provided`·`metadata`·`monitoring`·`pipeline`. 서비스는 `pipeline.active_load`의 `load_id`만 조회한다.

## 테스트

`uv run pytest data/tests`. DB 도구 테스트는 `uv run python -m unittest discover -s data/db` (DB 접속 테스트는 `DATABASE_URL`·`LOAD_ID`가 없으면 건너뜀). 제공 원본이 필요한 테스트는 `@pytest.mark.needs_data` (원본이 없으면 건너뜀, CI에는 원본이 없다).
