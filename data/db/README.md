# WATT PostgreSQL 적재 패키지 v2

> **새 저장소 경로 안내 (2026-10-27):** 이 문서는 이전 저장소(WATT_SERVICE) 기준으로 쓰였다. 경로 대응: `DB/` → `data/db/`, `METADATA/` → `data/evidence/`(생성기 `data/src/watt_data/evidence/build.py`), `watt_common` → `watt_data.evidence`, `scripts/db_*.sql` → `infra/db/`, `scripts/*.sh·*.py` → `infra/scripts/`, `docs/결정로그/` → `docs/decisions/legacy/`. 본문의 `EVIDENCE/`도 `data/evidence/`다.
>
> **옮기지 않은 파일 (2026-10-31 정리):** 아래는 이 폴더에 없다. 원본은 이전 저장소 `main`(`7e5d3ab`)에 있다. 본문에서 이 파일들을 가리키는 곳은 이전 저장소 기준 기록이다.
>
> | 이 문서가 가리키는 것 | 이전 저장소 위치 |
> |---|---|
> | `HANDOVER.md`(서버 담당 인계 메모), `HANDOVER.db_python_precheck_20261026.md` | `DB/` |
> | `results/`(`pg16_check.log`, `b_plan_3b_20261026/`, `schema_rename_20261026/` 등 검증 기록) | `DB/results/` |
> | `scripts/pg16_schema_rename_check.sh`(스키마 이름 전환·되돌리기 검증) | `DB/scripts/` |
> | 근거 테스트 실행 로그 `test_run.log`(2026-10-21, 40개 통과) | `METADATA/results/` |
>
> **현재 값 (2026-10-31, `main` `9b7612e`에서 ETL만 다시 실행):** `load_id` `d3074d6d94bbc625…`, `evidence_build_id` `20261021T063836Z-3672598b`, `checks_passed` 8개. 아래 블록의 `002f1165…`와 입력·`mapping.json`·근거 파일은 같고 `etl.py` 바이트만 다르다. 새 저장소로 옮길 때 서식(ruff)을 맞추고 import를 나눴으며, 오류 문구 속 경로 1곳(`DB/admin` → `data/db/admin`)을 고쳤다. 생성하는 SQL의 동작은 같다. PG16 검증 재실행은 [아래 '상태' 절](#상태)의 명령을 쓴다.

작성: 2026-10-22. 대상: 서버 담당(적재·조회 연결), 패키지 작성자(v1 대비 변경 확인).

> **이전 안내(2026-10-26): B안 + 3-B 적재(2026-10-26. (갱신) PR #9로 `main` 반영. DEC-04·05 적용, DEC-06 논의 중(PR #11)·`make` 연결 없음·서버 미적용)**
> - 이름은 B안이다(사용자 결정). 폴더 `METADATA/`와 DB 스키마 `metadata`만 바뀌었다. 표 `metadata.gen_evidence_daily`, 열 `evidence_build_id`, ETL 인자 `--evidence`, 환경변수 `EVIDENCE_RESULTS`(값은 `data/evidence/results`), 적재 형식 `watt-pg-v2`, 알림 응답 0.1은 그대로다. DEC-08 명칭 통일은 넣지 않았다.
> - 관리자가 데이터 스키마를 `watt_loader` 소유로 미리 만들고, DB CREATE 없는 `watt_loader`가 적재할 수 있다. `etl.py --schema-mode precreated`가 이를 지원한다(DEC-20261026-06 3-B, 인프라 제안). 절차·계정·인프라 반영 항목: [`admin/README.md`](admin/README.md). 로컬 초기화는 기본값 `--schema-mode create` 그대로다.
> - 이 코드의 `load_id`는 `002f1165511c773d…`다. 같은 입력이고 `etl.py`만 바뀌었다(3-B). 검증 기록: 이전 저장소 `DB/results/b_plan_3b_20261026/`.
> - 아래 블록과 본문은 이전 단계 기록이다. 단계별 `load_id`: `main` 코드 `e222da14…`, DEC-05 코드 `32071b57…`.

> **이전 안내: DB 스키마 이름 전환(2026-10-26, 브랜치 `work/data-db-schema-metadata`, 작성 당시 담당자 승인 전·`main` 미반영·서버 미적용. 이후 PR #9로 `main` 반영)**
> - 근거 3개 표의 DB 스키마가 `evidence`에서 `metadata`로 바뀌었다(`metadata.facility_crosswalk`·`metadata.gen_evidence_daily`·`metadata.capacity_history`, 조회 인덱스 `metadata_*_lookup`). 결정 기록 [DEC-20261026-05](../docs/decisions/legacy/DEC-20261026-05-DB스키마-metadata-이름변경.md)(제안).
> - 같은 입력이어도 DEC-05 코드의 `load_id`는 `32071b57…`이다(`etl.py`·`mapping.json` 변경). `evidence_build_id`는 그대로다. 3-B 뒤 값은 위 블록.
> - 아래 본문과 `HANDOVER.md`·`validation_sample.json`·`results/pg16_check.log`(`HANDOVER.md`·`results/`는 이전 저장소 `DB/`)는 2026-10-22 evidence 스키마 판(`load_id` `e222da14…`) 기록이라 고치지 않았다. 본문의 `evidence.<표>`는 `metadata.<표>`로, `EVIDENCE/`는 `METADATA/`로 바꿔 읽는다.
> - 이미 `evidence`로 적재한 DB는 재적재하지 않고 [`migrations/20261026_schema_evidence_to_metadata/`](migrations/20261026_schema_evidence_to_metadata/README.md)의 사전 점검·적용·되돌리기 SQL로 바꾼다. 새 DB는 그대로 `etl.py` → `load.sql`이다.
> - 임시 PostgreSQL 16 검증: `scripts/pg16_check.sh`(신규 설치 9단계), `scripts/pg16_schema_rename_check.sh`(전환·되돌리기, 이전 저장소에만 있음). 로그는 이전 저장소 `DB/results/schema_rename_20261026/`.
> - (후속 보완, 2026-10-26) 두 PG16 스크립트의 psycopg Python은 `DB_PY`로 지정한다(미설정이면 기존 기본값 `data/db/.venv/bin/python`). 확인에 실패하면 로그·컨테이너를 만들기 전에 종료코드 2로 멈춘다. `data/db/.venv`를 저장소 안에 두면 `preflight` 누출 검사가 그 안의 라이브러리 소스까지 읽으므로 저장소 밖 venv를 권한다. 규칙: [`scripts/db_python.sh`](scripts/db_python.sh).
> - (후속 보완, 2026-10-26) DB 테스트의 `WATT_POC_INPUT`·`EVIDENCE_RESULTS`: 미설정이면 각 기본 경로(근거는 `data/evidence/results`)(없으면 이유를 적고 건너뜀). 명시하면 그 폴더만 쓰며, 빈 값·공백, 없는 경로, 폴더가 아님, 소비하는 필수 파일 누락(데이터 검사 5개, 계약 검사 4개)이면 건너뛰지 않고 실패한다(종료코드 0이 아님). 상대 경로는 현재 작업 디렉터리 기준. 쓰지 않을 때는 빈 값으로 두지 말고 변수를 지운다(unset). 규칙: [`input_paths.py`](input_paths.py).

## 상태

| 항목 | 결과 |
|---|---|
| 입력 | 제공 00~04 + `data/evidence/results`의 최신 근거 구조(`alerts.json`, `gen_evidence_daily.jsonl`, `build_info.json`, 대응표·용량 이력 CSV) |
| PostgreSQL 16 실제 검증 | 임시 컨테이너에서 통과: 최초 적재, `verify.sql` 기대값, 같은 파일 재적재 시 행 수 불변, 변조 적재 시 롤백(빈 DB·적재 후 모두), 검토 전 활성화 거부 |
| 조회 계약 | `repository.py` 결과가 파일 기반 `watt_data.evidence.alert_query`·`alert_compare`(= `data/evidence/ALERT_API.md`)와 **알림 39건 전체에서 같음**(목록 필터 10종, 상세, 전후 기간 일수 7·1·3·31, 설비 비교, 오류 동작). 값·자료형(int/float/null 구분)·목록 순서·해당일자·출처·한계·JSON 텍스트까지 비교 |
| 이번 범위 밖 | 서버 API의 DB 전환, 서비스 활성화(`REVIEWED` 지정·`activate.sql` 실행), 운영 DB 적재. 파일 기반 함수는 그대로 유지 |

검증 기록: 이전 저장소 `DB/results/pg16_check.log`(evidence 버전 인계 증거). 다시 돌리기: `DB_PY=<psycopg가 있는 Python> data/db/scripts/pg16_check.sh '/경로/교육생 PoC용 자료' [data/evidence/results] [로그 경로]`(docker의 postgres:16 사용, 운영 DB에 연결하지 않음). `DB_PY`를 안 주면 `data/db/.venv/bin/python`을 쓴다([`scripts/db_python.sh`](scripts/db_python.sh)). 9단계가 쓰는 `watt_data`는 스크립트가 `data/src`를 `PYTHONPATH`에 붙여 불러오므로 psycopg만 설치한 venv면 된다(2026-10-31 변경, 전에는 `ModuleNotFoundError: watt_data`로 9단계 실패). 로그 기본값은 `data/db/out/pg16_check_<UTC시각>_<PID>.log`(git 추적 안 함)이고, 지정한 로그 파일이 이미 있으면 ETL·DB·컨테이너 작업 전에 중단한다(2026-10-24 변경).

## v1 대비 변경

| 항목 | v1 | v2 |
|---|---|---|
| 알림 입력 | `alerts.csv`(현재 형식에서 헤더 불일치로 중단) | `alerts.json`. 해당일자·한계·근거 출처·근거 수집본을 `raw_record`에 그대로 보존 |
| 날짜별 근거 | `gen_evidence_daily.csv`(문장·짧은 상태 문자열) | `gen_evidence_daily.jsonl`. 출처별 상태·값·일치 여부·확인 불가 사유·적용 범위·수집 ID를 구조 그대로 보존 |
| 알림-근거 연결 | 시작~종료 전체를 조인(예: `UNIT_CORRECTED-BR-PV03` 181행) | `monitoring.alert_dates`(해당일자)로만 조인(180행) |
| 식별자 | `build_id` 하나(적재 해시). 근거 `build_id`와 이름 충돌 | `load_id`(적재) / `evidence_build_id`(근거 생성) 분리. 응답의 `build_id`는 ALERT_API.md대로 근거 생성 ID |
| 적재 전 검증 | 건수·수치 대조 | + 제공 00·01 해시 = 근거 생성 때 해시, 근거·알림 build_id 일치, 누락 날짜 일치, 근거 상태 = 01 상태, 해당일자 조건. 하나라도 어긋나면 SQL을 만들지 않고 중단 |
| 고정 경고 | "고정 누락 목록·최신 폴더 선택 검토 필요" | 삭제. 실제로 통과한 검증 목록(`checks_passed`)을 기록 |
| 조회 어댑터 | CSV 문자열(`""`, `"181"`)을 그대로 반환 | 파일 기반과 같은 응답 조립 함수를 써서 같은 JSON 반환(null·숫자형 유지) |
| 테이블 이름 | `pipeline.builds`, `pipeline.active_build` | `pipeline.loads`, `pipeline.active_load` |

## 파일

| 파일 | 역할 |
|---|---|
| `HANDOVER.md` | (이전 저장소 `DB/`에만 있음) **서버 담당 인계 메모**: 인계 대상 ID, 기존 구조 대조, 실행 순서·완료 기준, 검토 체크리스트 |
| `check_existing_schema.sql` | 대상 DB의 기존 구조를 v2 기대 구조와 대조(읽기 전용) |
| `etl.py` | 입력 검증 → `validation.json`·`schema.sql`·`load.sql` 생성. 표준 라이브러리만 사용, DB 연결 없음 |
| `mapping.json` | 파일별 형식(csv/jsonl/json_array)·헤더·자료형·업무 키·JSON 필드 경로 |
| `schema.sql` | 테이블 정의(참고용. `load.sql`에 포함됨) |
| `verify.sql` | 적재 후 행 수·합계·0·NULL, 근거-01 대조, 해당일자 연결 확인 |
| `activate.sql` | 검토를 마친 적재만 서비스 포인터로 지정 |
| `repository.py` | 진입점: 서버용 조회 어댑터 `watt_data.db.repository`(목록·상세·전후 기간·설비 비교)를 그대로 내보냄 |
| `test_etl.py` | 값 변환 9개 |
| `test_dataset.py` | 실제 입력 검증 3개 + 적재 중단 조건 8개 |
| `test_db_contract.py` | 비교기 자체 1개 + 파일↔DB 동등성 7개(DB 필요) |
| `scripts/pg16_check.sh` | 임시 PostgreSQL 16 컨테이너 전체 검증 |
| `migrations/20261026_schema_evidence_to_metadata/` | (2026-10-26 추가) 기존 DB의 `evidence` 스키마를 `metadata`로 바꾸는 사전 점검·적용·되돌리기 SQL과 실행 안내 |
| `scripts/pg16_schema_rename_check.sh` | (이전 저장소 `DB/scripts/`에만 있음) (2026-10-26 추가) 임시 PostgreSQL 16에서 스키마 이름 전환·되돌리기 검증 |
| `scripts/query_snapshot.py` | (2026-10-26 추가) 파일 기반·DB 기반 조회 결과 138사례를 떠서 바이트 비교 |
| `test_migration_sql.py` | (2026-10-26 추가) 전환 SQL의 기대 구조가 `mapping.json`·`etl.py`와 같은지, 옛 스키마 참조 잔존 여부(DB 없이 6개) |
| `input_paths.py`, `test_input_paths.py` | (2026-10-26 후속 추가) DB 테스트의 `EVIDENCE_RESULTS` 확인 규칙과 그 테스트(실제 unittest 프로세스 종료코드 포함 7개) |
| `scripts/db_python.sh` | (2026-10-26 후속 추가) `pg16_check.sh`가 쓰는 psycopg Python(`DB_PY`) 확인 |
| `expected_generation.json` | 설비별 01 행 수·합계·0건수 기준값 |
| `validation_sample.json` | 현재 입력의 ETL 검증 결과(DB 실행 결과 아님) |

## 식별자

| 이름 | 값 예 | 뜻 |
|---|---|---|
| `load_id` | `e222da14…` (64자) | 이 적재 묶음. 입력 파일 해시 + `mapping.json` + `etl.py` 내용의 해시. 입력이나 ETL이 바뀌면 새 `load_id` |
| `evidence_build_id` | `20261021T063836Z-3672598b` | 근거표 생성 실행(`build_info.json`의 `build_id`). `pipeline.loads`와 근거·알림 테이블에 저장 |
| 응답의 `build_id` | = `evidence_build_id` | `ALERT_API.md` 계약 그대로 |

## 데이터 구조

| 테이블 | 행 수 | 업무 키 | 원본 |
|---|---:|---|---|
| provided.facilities | 8 | 설비ID | 00 |
| provided.generation_daily | 6,506 | 설비ID + 일자 | 01 |
| provided.weather_daily | 1,096 | ASOS지점 + 일자 | 02 |
| provided.smp_daily | 1,035 | SMP지역 + 일자 | 03 |
| provided.smp_hourly | 24,840 | SMP지역 + 일자 + 정산시간(1~24) | 03 시간 열 |
| provided.integrated_daily | 6,506 | 설비ID + 일자 | 04 |
| evidence.facility_crosswalk | 8 | 설비ID | facility_crosswalk.csv |
| evidence.gen_evidence_daily | 6,516 | facility_id + date | gen_evidence_daily.jsonl |
| evidence.capacity_history | 74 | 설비ID + 출처 + 버전 + 적용 시작·종료 | capacity_history.csv |
| monitoring.alerts | 39 | 알림ID (`순번` = alerts.json 순서) | alerts.json |
| monitoring.alert_dates | 1,141 (= 알림 일수 합) | 알림ID + 일자 | alerts.json 해당일자 |

- 모든 데이터 테이블의 기본 키는 `(load_id, row_key)`. `row_key`는 업무 키의 SHA-256이며 입력 중복은 적재 전에 거부함.
- `raw_record`: CSV 원본은 `jsonb`(원래 문자열 보존), JSON 원본(알림·근거)과 `pipeline.loads.source_build_info`는 **키 순서까지 보존하는 `json`**. 행 해시는 키 순서와 무관하게 계산함.
- 형식 있는 열(예: `provided_generation_kwh numeric`, `일수 integer`)은 조회·검증용이고, 응답은 `raw_record`에서 만듦.
- 수치는 `numeric`, Python에서는 `Decimal`. 이용률은 원본 비율 그대로.
- 03의 01~24시는 정산시간으로 보존(24시를 다음 날 00시로 바꾸지 않음). 04는 원본 그대로 독립 적재. 2026 API 기상은 provided에 섞지 않음.
- `SB-PV01+SB-PV02`는 과거 API 합산 식별자로 용량 이력에서만 허용.
- 이 테이블들의 내부 메타데이터를 평가(채점) 답변의 evidence로 쓰지 않음. 평가 응답은 00~04 파일명과 원래 스키마를 따름.

## 적재 중단 조건 (`etl.py`)

아래 중 하나라도 어긋나면 `ValueError`로 중단하고 SQL을 만들지 않음.

- 제공 00·01 SHA-256 ≠ `build_info.inputs`(근거표를 만들 때 쓴 파일) → 같은 입력으로 근거표를 다시 생성해야 함
- `alerts.json`·`gen_evidence_daily.jsonl`의 `build_id` ≠ `build_info.build_id`
- `build_info`의 건수·알림 유형별 건수·누락 날짜 ≠ 실제 파일
- 근거의 제공 상태(`값 있음`·`0값`·`값 결측`·`행 없음`)·발전량·원본값·용량 ≠ 01
- 알림 해당일자: 개수 ≠ 일수, 정렬·중복 위반, 처음·끝 ≠ 시작·종료, 근거에 없는 날짜
- CSV 헤더 불일치, 중복 키, 필수 필드·키 결측, 미등록 설비ID, 자료형 오류

## 서버 담당 실행 순서

`DATABASE_URL`은 기존 환경 설정이나 보안 입력으로 설정하고 문서·Git에 저장하지 않음. `psql` 클라이언트 필요.

1. **ETL 검증·SQL 생성** (DB 연결 없음)
   ```bash
   uv run python data/db/etl.py --provided '/실제/교육생 PoC용 자료' --evidence data/evidence/results --output data/db/out --emit-sql
   ```
   `data/db/out/validation.json`의 `load_id`, `evidence_build_id`, `checks_passed`(8개)를 확인.
2. **적재** — DDL·적재·행 해시 검증이 한 트랜잭션. 오류 시 커밋 안 됨.
   ```bash
   psql "$DATABASE_URL" -X -f data/db/out/load.sql
   ```
3. **적재 확인** — 결과를 `validation.json`·`expected_generation.json`과 비교. "0행이어야 함" 쿼리 4개는 결과가 비어 있어야 함.
   ```bash
   psql "$DATABASE_URL" -X -v load_id='<load_id>' -f data/db/verify.sql
   ```
4. **조회 동등성 확인**(권장) — 서버 DB에서 파일 기반 결과와 같은지. 파일 기반 비교 함수가 00·01을 읽으므로 경로를 지정. psycopg가 있는 Python에 `PYTHONPATH=data/src`를 준다(`repository.py`가 `watt_data`를 import).
   ```bash
   DATABASE_URL=... LOAD_ID='<load_id>' WATT_POC_INPUT='/실제/교육생 PoC용 자료' PYTHONPATH=data/src \
     <psycopg Python> -m unittest discover -s data/db -p 'test_db_contract.py' -v
   ```
   psycopg가 없거나 `DATABASE_URL`·`LOAD_ID`가 비면 동등성 7개가 건너뛰고도 `OK`가 나온다. `skipped` 수를 확인한다.
5. **검토 후 표시** — 검토 담당이 해당 `evidence_build_id`의 `data/evidence/results/verification_log.md`(2026-10-21 근거 생성 검증 기록)와 근거 테스트 결과를 확인한 뒤. 그 기록이 가리키는 `test_run.log`(40개)는 옮기지 않았다(이전 저장소 `METADATA/results/`). 새 저장소에서는 `uv run pytest data/tests/test_evidence_rules.py data/tests/test_alert_query.py data/tests/test_alert_compare.py` = 41개(같은 40개 + 근거 폴더 기본값 테스트 1개)로 다시 확인한다:
   ```sql
   UPDATE pipeline.loads SET upstream_quality='REVIEWED'
   WHERE load_id='<검토를_마친_load_id>' AND status='VALIDATED';
   ```
6. **활성화** — 검토 전이면 거부됨.
   ```bash
   psql "$DATABASE_URL" -X -v load_id='<검토를_마친_load_id>' -f data/db/activate.sql
   ```

5~6과 서버 API의 DB 전환은 이번 작업 범위가 아님. 전환 전까지 서버는 파일 기반 함수(`watt_data.evidence.alert_query`·`alert_compare`)를 써도 응답이 같음.

## 서버 연결 (`watt_data.db.repository`)

```python
import psycopg
from watt_data.db.repository import (
    get_active_load,
    get_alert_list,
    get_alert_detail,
    get_alert_period_comparison,
    get_alert_facility_comparison,
)

with psycopg.connect(DATABASE_URL) as conn:
    load_id = get_active_load(conn)  # 요청 동안 이 load_id 유지
    items = get_alert_list(conn, load_id, {"facility_id": "SB-PV01"})
    detail = get_alert_detail(conn, load_id, "MISSING_ROW-SB-PV01-2024-12-12")
    period = get_alert_period_comparison(conn, load_id, "MISSING_ROW-SB-PV01-2024-12-12", days=7)
    facilities = get_alert_facility_comparison(conn, load_id, "MISSING_ROW-SB-PV01-2024-12-12")
```

- 반환 형식·자료형·null 의미는 `data/evidence/ALERT_API.md`와 같음. 응답 조립은 `watt_data.evidence`의 같은 함수를 쓴다. 본문은 `data/src/watt_data/db/repository.py`이고, 이 폴더의 `repository.py`는 같은 이름을 내보내는 진입점이다(계약 테스트·`scripts/`가 `import repository`로 씀). 진입점은 import 경로를 추가하지 않으므로 uv 작업공간 환경에서 실행하거나 `PYTHONPATH=data/src`를 준다.
- 기본으로 `REVIEWED`·`VALIDATED` 적재만 조회. 검증용으로만 `require_reviewed=False`.
- 의존성: psycopg 3(`watt-data[db]` = `psycopg[binary]>=3.2,<3.3`). `watt_data.db`는 psycopg를 import 하지 않는다. 연결 생성·인증·HTTP 응답은 서버 담당 영역.
- 계정: `watt_app`(데이터 스키마 읽기는 `admin/grant_data_read.sql`). 2026-10-31 임시 PG16에서 db-init → 스키마 준비·읽기 권한 → `watt_loader` 적재 → 검토·서비스 지정 순서로 올리고, `watt_app`·백엔드 환경(`watt-be` + psycopg)으로 알림 39건 목록·상세·기간(7일)·설비 비교와 오류 3종이 파일 기반 결과와 같음을 확인했다.
- 같은 `load_id`의 내용은 바뀌지 않으므로 어댑터가 알림·대응표·제공 00·01을 `load_id`별로 메모리에 캐시함.

| 예외 | 서버 응답 제안 |
|---|---|
| `AlertNotFoundError` | 404 |
| `ValueError`(필터 키, days 범위) | 400 |
| `LoadNotAvailableError`(적재 없음·미검증·미검토·서비스 적재 미지정) | 503 |
| `InputMismatchError` | 503 |
| `EvidenceIntegrityError`(해당일자 연결 불일치) | 500 |

## 테스트 결과 (2026-10-22, 이전 저장소)

| 테스트 | 결과 |
|---|---|
| `test_etl.py` 9개, `test_dataset.py` 11개, 비교기 1개 | 통과(DB 없이) |
| `scripts/pg16_check.sh` | 9단계 통과, 동등성 7개 포함(이전 저장소 `DB/results/pg16_check.log`) |
| 저장소 `tests/` 40개(파일 기반 함수) | 통과. 응답 조립 함수를 나눈 뒤에도 샘플 JSON 4종과 동일. 새 저장소에서는 위 5단계의 41개 |

## 남은 확인 (서버 환경)

- 서버 PostgreSQL에서 적재·재적재·`verify.sql`·동등성 테스트 실행
- 적재 계정과 조회 계정 권한 분리, 동시 실행 시 활성 적재 전환
- `CREATE TABLE IF NOT EXISTS`는 마이그레이션 도구가 아님. 같은 이름의 v1 테이블(`pipeline.builds` 등)이 이미 있으면 먼저 확인. 이후 열 변경은 별도 migration으로 관리

PostgreSQL INSERT/ON CONFLICT 공식 참고: https://www.postgresql.org/docs/16/sql-insert.html
