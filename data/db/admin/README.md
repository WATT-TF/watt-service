# 데이터 스키마 사전 생성과 제한 계정 적재(DEC-20261026-06 3-B, B안 이름 체계)

> **새 저장소 경로 안내 (2026-10-27):** 이 문서는 이전 저장소(WATT_SERVICE) 기준으로 쓰였다. 경로 대응: `DB/` → `data/db/`, `METADATA/` → `data/evidence/`(생성기 `data/src/watt_data/evidence/build.py`), `watt_common` → `watt_data.evidence`, `scripts/db_*.sql` → `infra/db/`, `scripts/*.sh·*.py` → `infra/scripts/`, `docs/결정로그/` → `docs/decisions/legacy/`. 검증 기록(`results/`, `HANDOVER*.md`)은 옮기지 않았다(이전 저장소 참고).


대상: 인프라(서버 DB 초기화·적재 절차), 데이터(적재), 백엔드(조회 계정).
- 공용·운영 서버에는 적용하지 않았다.
- (2026-10-26 갱신) PR #9(`ba166f8`)로 `main`에 반영됐다. DEC-04·05는 적용, DEC-06은 논의 중(데이터·인프라 합의, 백엔드·LLM·UI 확인 대기, PR #11)이다. `make` 연결은 남아 있다.
- DEC-06은 인프라의 제안이다. 데이터 쪽 의견은 이 문서와 인계 요약에 적었고, DEC-06 승인 표는 고치지 않았다.

## 인계 요약

| 항목 | 내용 |
|---|---|
| 담당자 | 데이터 쪽 구현: 어채은(데이터 결정 리드, `CONTRIBUTING.md` 브랜치 표). 서버 반영: 양세윤(인프라 결정 리드, DEC-06 제안자) |
| 작업 브랜치 | `work/data-3b-precreated-load`. (2026-10-26 갱신) 인프라 골격과 합친 `work/main-integration-20261026`으로 push해 PR #9로 병합했고, 두 브랜치는 병합 뒤 삭제했다 |
| 담당 범위 | 포함: `data/db/etl.py --schema-mode create\|precreated`, 이 폴더의 관리자 SQL 2개, `data/db/test_admin_sql.py`, `tests/integration/verify_3b_load.py`, 검증 기록 `data/db/results/b_plan_3b_20261026/`, 관련 안내. 범위 밖: 인프라 파일(`infra/db/db_init.sql`·`Makefile`·`docker-compose.yml`·`.dockerignore`, 브랜치 `work/infra-skeleton`), 공용 서버 적용, 실제 검토·활성화, DEC-08 명칭 통일 |
| 작업 기준 커밋 | `bc4fb52bf895894c48fd1682ba02b609de38da3c`(3-B 사전 생성 모드). 그 기준은 DB 최종 통합 후보 `4b4ae9cc47f56d890a2002ff0f40072f3894d3d3`다. 그 위에 `main` `094bec0770e57db8a2944fe73d93c0a6fdc4d78f`을 merge했다(문서 충돌 7개 해결, 코드 변경 없음) |
| 검증 대상 코드 커밋 | `36a476d635aafdf9eb81d46cc08db8da67834d98`. 그 뒤 커밋은 문서와 검증 기록뿐이다 |
| 현재 변경 내용 | 3-B: 사전 생성 모드(`CREATE SCHEMA` 없이 스키마 존재·소유자·다른 소유자 객체·TEMP를 확인하고, `precheck.sql`도 출력), 관리자 SQL 2개, 정적 테스트, 제한 계정 PG16 검증기. 검증기에 `verify.sql` 단계와 사전 점검 실패 사례를 추가했다. 최신 `main` merge. 이 안내와 검증 기록 |
| 검증 명령·결과·근거 | [검증 기록](../results/b_plan_3b_20261026/README.md) 참고. 요약: 3-B 54개 기대대로(정상 22·예상 실패 32), create 모드 `pg16_check.sh` 9단계, DEC-05 전환 PASS 52·독립 검증 35, `PREFLIGHT_OK`(pytest 232), 문서 검사 오류 0, DB 단위 테스트 42 통과·7 skip(DB 연결 계약 테스트, PG16 실행에서 통과) |
| 미실행 검증과 이유 | 공용·운영 DB(범위 밖), 인프라 compose(`make db-init`)와 결합 실행(인프라 브랜치 파일이라 수정·실행하지 않음), GitHub Actions(`on: []`), PostgreSQL 16.15 외 버전, 다른 팀원 PC, 실제 검토·활성화 |
| 의존 사항·결정 대기 | 선행: #6·#7((2026-10-26 갱신) `main` 반영), [DEC-20261025-04](../../docs/decisions/legacy/DEC-20261025-04-근거폴더-METADATA-이동.md)(폴더, 제안), [DEC-20261026-05](../../docs/decisions/legacy/DEC-20261026-05-DB스키마-metadata-이름변경.md)(스키마, 제안). 결정 대기: DEC-06 3-B(인프라 제안, 데이터 의견 기록 대기), [DEC-20261025-03](../../docs/decisions/legacy/DEC-20261025-03-대용량-근거파일-보관.md) 대상 경로 변경 확인(인프라). 결정할 사람: 데이터 어채은, 인프라 양세윤 (2026-10-26 갱신) DEC-04·05 적용(인프라 구두 확인, 사용자 전달), DEC-03 대상 경로는 그 확인에 포함, DEC-06 논의 중(데이터·인프라 합의, 백엔드·LLM·UI 대기)(PR #11) |
| 다음 작업 순서 | (2026-10-26 갱신) 1) 인프라 결정 리드: 5절에 남은 항목(`make`·compose 연결, DEC-06 정정, DB 접속 안내)과 7절 보완 2) DEC-06·07의 백엔드·LLM·UI 확인(DEC-04·05 인프라 확인과 DEC-06 데이터 의견은 PR #11로 기록됨) 3) 승인 뒤 서버 반영(인프라). 작성 당시 순서(반영 순서·PR base 결정 → push·PR)는 PR #9로 끝났다 |
| 관련 PR | (2026-10-26 갱신) [#9](https://github.com/WATT-TF/WATT_SERVICE/pull/9)(병합). 작성 당시에는 없음 |
| 작업 상태 | 작성 완료(검토·결정 대기) |
| 원격 반영 상태 | (2026-10-26 갱신) push됨(통합 브랜치, 병합 뒤 삭제) |
| 검증 상태 | 통과(로컬 임시 PostgreSQL 16.15) |
| 통합 상태 | (2026-10-26 갱신) 병합됨(`main`, `ba166f8a489012279119027f10b2ffb1d2ec887a`). 서버 적용은 별도 |
| 마지막 확인 시점 | 2026-10-26 12:30 KST. 원격 `main` `094bec0`, 인프라 `work/infra-skeleton` `6e6a876`를 조회했다. 위 검증은 `36a476d`에서 새로 실행했다. (2026-10-26 갱신) PR #9 병합과 병합 결과 tree가 검증한 tree와 같음을 확인했다 |

## 1. 이름 계약(B안)

사용자 결정(2026-10-26, 데이터 결정 리드): 폴더와 DB 스키마만 `metadata`로 둔다. 표·열·파일·인자·환경변수·알림 응답은 기존 이름을 유지한다. 값은 이 브랜치 코드에서 확인했다.

| 대상 | 이름·값 | 근거 |
|---|---|---|
| 근거 폴더 | `METADATA/`(결과 `data/evidence/results/`) | DEC-04 |
| 근거 생성기 | `data/src/watt_data/evidence/build.py` | 유지 |
| 근거 일별 파일 | `data/evidence/results/gen_evidence_daily.jsonl`·`.csv` | 유지 |
| DB 데이터 스키마 | `pipeline`·`provided`·`metadata`·`monitoring`(`data/db/etl.py` `DATA_SCHEMAS`) | DEC-05 |
| 근거 표 | `metadata.gen_evidence_daily`·`metadata.facility_crosswalk`·`metadata.capacity_history` | 표 이름 유지 |
| 빌드 ID 열 | `evidence_build_id`(`pipeline.loads`·근거 일별 표·`monitoring.alerts`) | 유지 |
| `mapping.json` `area` | `provided`·`evidence`(입력 폴더 구분, 스키마 아님) | 유지 |
| ETL 인자 | `--provided`, `--evidence <data/evidence/results 폴더>`, `--output`, `--emit-sql`, `--schema-mode create\|precreated`(기본 `create`) | `--schema-mode`만 추가 |
| 환경변수 | `EVIDENCE_RESULTS`(값은 `data/evidence/results` 폴더 경로), `WATT_POC_INPUT`, `DB_PY` | 이름 유지. 이름과 값이 가리키는 폴더는 다르다 |
| 적재 형식 | `etl_version` `watt-pg-v2` | 유지 |
| 알림 응답 | `alert_list/0.1`·`alert_detail/0.1`, 필드 `daily_evidence`·`evidence_collected_at`, 예외 `EvidenceIntegrityError` | 유지 |
| 평가·UI 답변 JSON | `evidence`(06 스키마) | 유지 |
| 기존 DB 전환 | `data/db/migrations/20261026_schema_evidence_to_metadata/`(스키마 이름만) | DEC-05, 유지 |
| DEC-03 크기 예외 | 정확한 경로 한 건 `data/evidence/results/gen_evidence_daily.jsonl` 30 MiB, 그 밖 10 MiB | 경로 변경 확인 대기 |

이 후보에 넣지 않은 것: DEC-08 명칭 통일. 표 `gen_metadata_daily`, 열 `metadata_build_id`, `watt-pg-v3`, 알림 응답 0.2, `build_metadata.py`, `--metadata`, `METADATA_RESULTS`, 표·열 이름 전환 마이그레이션 `20261026_metadata_naming`이 여기에 해당한다. 작성자 로컬 보관 브랜치 `archive/data-metadata-naming-dec08`(`675d085`, push 안 함)에 남아 있다.

## 2. 계정과 권한

| 계정 | 데이터 스키마 4개 | DB 권한 | 할 수 있는 것 | 하지 못하는 것 |
|---|---|---|---|---|
| 관리자(인프라 `watt`, 로컬 검증 `postgres`. superuser) | 만들고 소유자를 적재 계정으로 지정 | 모두 | 스키마 준비, 읽기 권한 부여, DEC-05 전환 | 해당 없음. 평소 적재·조회에 쓰지 않는다 |
| `watt_loader` | **소유자** | CONNECT·TEMP. **CREATE 없음** | 스키마 안 표·인덱스 생성·변경·삭제(DDL), 행 쓰기, 적재·검토 표시 저장·활성화 | 새 스키마 생성(`CREATE SCHEMA IF NOT EXISTS`도 거부), 다른 스키마·서비스 영역(`app`·`rag`·`lg`) 접근 |
| `watt_app`·`watt_readonly` | `USAGE` + 표 `SELECT` | CONNECT | 데이터 조회, `verify.sql`, 파일↔DB 계약 테스트 | INSERT·UPDATE·DELETE·TRUNCATE·CREATE·ALTER·DROP(검증에서 거부 확인) |

- `watt_loader`는 스키마 소유자다. 그래서 데이터 스키마 안에서 DDL 권한을 가진다. 실수나 유출이 있으면 데이터 표를 지우거나 바꿀 수 있다. 이 점에서 3-C(관리자가 표까지 만들고 적재 계정은 행 쓰기만)보다 넓다.
  - 대신 DB CREATE가 없어 새 스키마는 만들 수 없다.
  - 그래서 적재 계정 비밀번호는 적재 절차에만 쓰고, 서비스·조회에는 조회 계정을 쓴다.
- 조회 계정의 읽기 권한은 두 가지로 생긴다.
  - 이미 있는 표: `GRANT SELECT`
  - 앞으로 적재 계정이 만들 표: `ALTER DEFAULT PRIVILEGES FOR ROLE watt_loader`. 기본 권한은 표를 실제로 만드는 역할에 걸어야 한다.
- PostgreSQL 16은 `CREATE SCHEMA IF NOT EXISTS`에서도 DB CREATE 권한을 먼저 검사한다. 이미 있는 자기 소유 스키마여도 마찬가지다(검증에서 확인). 그래서 관리자가 스키마를 미리 만들어도 기존 `load.sql`(create 모드)은 적재 계정에서 실패한다. 3-B에는 `--schema-mode precreated`가 필요하다.

## 3. 새 DB 절차

`DATABASE_URL` 값과 비밀번호는 문서·Git에 남기지 않는다.

| 순서 | 실행 계정 | 명령 | 성공 기준 / 멈추는 경우 |
|---|---|---|---|
| 0 | 관리자(인프라) | `make db-init`(인프라 `infra/db/db_init.sql`): 계정 3개 NOSUPERUSER·NOCREATEDB·NOCREATEROLE, 대상 DB | 인프라 브랜치 기준 |
| 1 | 관리자 | `psql "$ADMIN_DATABASE_URL" -X -v loader_role=watt_loader -f data/db/admin/prepare_data_schemas.sql` | 스키마 4개 소유자 `watt_loader`, `db_create=f`, `db_connect=t`, `db_temp=t`. 적재 계정이 없거나 superuser·createdb·createrole이면 종료코드 3. DB CREATE가 있거나 스키마 소유자가 다르면 종료코드 3이고 아무것도 바꾸지 않는다. 반복 실행해도 결과가 같다 |
| 2 | 관리자 | `psql "$ADMIN_DATABASE_URL" -X -v loader_role=watt_loader -v app_role=watt_app -v readonly_role=watt_readonly -f data/db/admin/grant_data_read.sql` | 첫 적재 전·후 모두 가능, 반복 안전 |
| 3 | 오프라인 | `uv run python data/db/etl.py --provided '<원본 00~04>' --evidence data/evidence/results --output <새 폴더> --emit-sql --schema-mode precreated` | `validation.json`의 `load_id`·`checks_passed` 8개. `load.sql`에 `CREATE SCHEMA` 없음. `precheck.sql` 생성 |
| 4 | `watt_loader` | `psql "$DATABASE_URL" -X -f <폴더>/precheck.sql` | 읽기 전용. `precheck OK`. 스키마 누락, 소유자 불일치, 다른 소유자 객체, TEMP 없음이면 종료코드 3 |
| 5 | `watt_loader` | `psql "$DATABASE_URL" -X -f <폴더>/load.sql` | 한 트랜잭션. 위와 같은 확인을 먼저 하고, 어긋나면 아무것도 만들지 않고 종료코드 3. 같은 `load_id`로 다시 적재해도 행이 바뀌지 않는다 |
| 6 | `watt_readonly`(또는 `watt_app`) | `psql "$DATABASE_URL" -X -v load_id='<load_id>' -f data/db/verify.sql` | 첫 행 `VALIDATED`·`UNREVIEWED`, "0행이어야 함" 쿼리 4개 빈 결과 |
| 7 | `watt_app`(권장) | `DATABASE_URL=… LOAD_ID=… WATT_POC_INPUT='<원본>' EVIDENCE_RESULTS=data/evidence/results PYTHONPATH=data/src <psycopg Python> -m unittest discover -s data/db -p 'test_db_contract.py' -v` | 파일 기반 조회와 같음. psycopg가 없거나 `DATABASE_URL`·`LOAD_ID`가 비면 동등성 7개가 건너뛰고도 `OK`가 나오므로 `skipped` 수를 확인한다 |
| 8 | 검토 담당(적재 계정 연결) | `UPDATE pipeline.loads SET upstream_quality='REVIEWED' WHERE load_id='<load_id>' AND status='VALIDATED';` | 사람이 근거 기록을 검토한 뒤에만 실행 |
| 9 | `watt_loader` | `psql "$DATABASE_URL" -X -v load_id='<load_id>' -f data/db/activate.sql` | 검토 전이면 거부(종료코드 3). TEMP가 필요하다 |

적재·활성화·스키마 전환은 같은 advisory lock(87001401)을 쓴다(리플레이는 따로 87001402, 아래 8절). 로컬 임시 DB 초기화는 기존 create 모드(`data/db/scripts/pg16_check.sh`) 그대로다.

## 4. 이미 데이터가 있는 DB

- `evidence` 스키마 DB(PR #9 전 `main` 코드로 적재): DEC-05 전환(`data/db/migrations/20261026_schema_evidence_to_metadata/`)을 먼저 한다.
  - 그 README대로, 스키마·표 소유 계정이 DB CREATE 권한을 가지고 실행한다. 스키마 이름 변경에는 DB CREATE가 필요하다.
  - 전환 뒤 소유자가 `watt_loader`가 아니면 사전 생성 모드의 점검이 "소유자 불일치"로 멈춘다. 소유권을 자동으로 바꾸지 않으므로 관리자가 정한다.
- 새 서버 DB를 이 절차로 만들면 처음부터 `metadata` 스키마다. 전환은 필요 없다.
- DEC-08의 표·열 이름 전환은 이 후보에 없다. 표 이름은 `metadata.gen_evidence_daily` 그대로다.

## 5. 인프라 반영 항목(`work/infra-skeleton`, 인프라 담당 반영)

작성 당시 이 브랜치는 인프라 파일을 바꾸지 않았다. 인프라 브랜치 `6e6a876`와 이 후보는 `git merge-tree` 기준 충돌이 없다(2026-10-26 확인). (2026-10-26 갱신) PR #9가 둘을 합쳐 `main`에 반영했다. 그 과정에서 `.dockerignore`와 `infra/db/db_init.sql` 주석을, PR #10에서 접속 안내의 DEC-05 링크를 사용자 지시로 고쳤다. 인프라 결정 리드 확인이 필요하다. 아래 오른쪽 끝의 갱신 표시가 처리 상태다.

| 파일·설정 | 현재(`6e6a876`) | 필요한 변경 |
|---|---|---|
| `infra/db/db_init.sql` 4~5행 주석 | "데이터 영역 스키마는 데이터 파트 SQL(`data/db/out/load.sql`)이 만든다. 권한은 적재 뒤 db-grants" | 3-B에서는 관리자가 `data/db/admin/prepare_data_schemas.sql`로 만든다(소유자 `watt_loader`). 사전 생성 모드 `load.sql`은 스키마를 만들지 않는다. 계정 속성(NOSUPERUSER·NOCREATEDB·NOCREATEROLE)은 지금 그대로 맞다. `watt_loader`에 DB CREATE를 주지 않는다 (2026-10-26 갱신) PR #9에서 주석만 정정. `prepare_data_schemas.sql` 호출 연결은 남음 |
| `Makefile` | `db-init`만 있음(`db-load`·`db-grants`·`smoke`는 DEC-06 1단계 계획) | 3절 순서를 대상으로 만든다. 1(스키마 준비)은 `db-init` 뒤 같은 대상이나 별도 대상(`db-prepare` 등). 2는 `db-grants`. 3~6은 `db-load`(`--schema-mode precreated`, 원본·`data/evidence/results` 경로 인자, 로그 보관). 6·7은 `smoke` (2026-10-26 갱신) 남음 |
| `docker-compose.yml` `db-init` 서비스 | `./infra/db/db_init.sql`만 마운트 | 1·2를 컨테이너에서 실행하려면 `data/db/admin/` 읽기 전용 마운트와 `psql -v loader_role=…` 인자를 더한다 (2026-10-26 갱신) 남음 |
| `.dockerignore` 18행 | `EVIDENCE/` | DEC-04가 반영되면 `METADATA/`(근거·데이터는 이미지에 넣지 않는다는 기존 의도 유지) (2026-10-26 갱신) PR #9에서 `METADATA/`로 바꿈 |
| `.env.example` | 데이터 쪽 줄은 이전 `main` 기준(`EVIDENCE/results` 주석) | 변수 이름 `EVIDENCE_RESULTS`는 그대로다. 값은 `data/evidence/results` 폴더다. 주석은 DEC-04 반영 뒤 `main`을 merge하면 자동으로 바뀐다(충돌 없음 확인) (2026-10-26 갱신) PR #9로 반영 |
| `.gitattributes` | 데이터 경로 줄은 이전 `main` 기준 | `main` merge로 `METADATA/** -text`가 들어온다. 인프라가 더한 줄과 충돌 없음 (2026-10-26 갱신) PR #9로 반영 |
| `docs/decisions/legacy/DEC-20261026-06-통합DB-운영과-계정.md` 3절 | ① `load.sql`이 `pipeline·provided·evidence·monitoring`을 만든다 ② 3-B "`load.sql` 변경 없음" ③ "스키마 이름이 바뀌면 `db_init.sql`도 바꿔야 함" | ① DEC-05 뒤 `metadata`. ② PostgreSQL 16에서는 `--schema-mode precreated`가 필요하다(2절, 데이터 쪽 구현 완료). ③ 스키마 목록은 `data/db/admin/prepare_data_schemas.sql`이 가지며 `etl.py`와 같은지 테스트한다. `db_init.sql`에 넣지 않아도 된다. 데이터 행의 의견은 데이터 결정 리드가 적는다 (2026-10-26 갱신) ②는 결정 내용 줄에 기록됨(PR #11). 3절 선택지 표 문구는 남음(인프라 담당 문서) |
| `docs/인프라/DB_접속_안내.md` | 80행: DEC-05 링크가 브랜치 주소 | `main` 반영 뒤 링크를 바꾼다. 표 이름은 바뀌지 않는다(`metadata.gen_evidence_daily`). `watt_loader` 행에 "데이터 스키마 소유자, 그 안에서 DDL 가능"을 더한다 (2026-10-26 갱신) 링크는 PR #10에서 고침. `make db-init` 설명과 `watt_loader` 행은 남음 |

## 6. 검증

- 명령과 결과: [검증 기록](../results/b_plan_3b_20261026/README.md).
- 정적 확인: `data/db/test_admin_sql.py`.
  - 스키마 목록이 `etl.py`와 같은지 본다.
  - 관리자 SQL이 DB CREATE를 주거나 소유권을 바꾸지 않는지 본다.
  - 기본 권한이 `FOR ROLE` 적재 계정인지 본다.
  - 사전 생성 모드에 `CREATE SCHEMA`가 없는지 본다.
- 이름 전환 전 체계로 같은 3-B를 처음 검증한 기록: `data/db/results/metadata_naming_20261026/3b_current_names/`(보존 기록, `bc4fb52` 기준, 50개).

## 7. 서버 반영 전 보완(독립 리뷰, 2026-10-26 추가)

새 DB 기본 절차에서 기능 결함은 없었다. 아래 3건은 자동 운영 판정과 기존 DB 권한에 관한 빈틈이다. `db-load`·`smoke`를 만들거나 기존 DB에 적용하기 전에 처리한다.

- **`verify.sql` 성공 판정:** 결과를 출력만 한다. 없는 `load_id`이거나 불일치 행이 있어도 종료코드는 0이다.
  - 자동 실행에는 적재 행이 정확히 1건인지, 상태가 허용값인지, "0행이어야 함" 쿼리 4개가 모두 0행인지 검사해 실패 시 비정상 종료하는 실행기가 필요하다. `tests/integration/verify_3b_load.py`의 같은 검사를 참고한다.
  - 수동으로 운용하면 사람이 결과를 확인한다.
- **`precheck.sql`의 역할 조건:** DB CREATE와 역할 속성을 출력만 하고 막지 않는다. 준비 뒤 적재 계정에 DB CREATE가 생겨도 `precheck OK`가 나온다.
  - 운영 점검에서 superuser·createdb·createrole·DB CREATE를 막거나, 역할 점검 단계를 따로 둔다.
  - DEC-05 전환에 임시로 준 DB CREATE는 회수하고, 회수됐는지 확인한다.
  - `etl.py`를 고치면 `load_id`가 바뀐다.
- **기존 쓰기 권한:** `grant_data_read.sql`은 권한을 더하기만 한다. 조회 계정에 이미 있던 쓰기·DDL 권한은 남는다.
  - 기존 DB에 적용하기 전에 데이터 스키마 4개의 유효 권한(직접·PUBLIC·상속)을 점검한다.
  - 예상 밖 권한이 있으면 관리자가 확인할 때까지 멈춘다.

## 8. 리플레이 표(`replay_schema.sql`, 2026-10-31 추가)

- `replay_schema.sql`은 `uv run python -m watt_data.replay.schema`의 출력이다. 직접 고치지 않고 생성기를 고친 뒤 다시 만든다(`data/tests/test_replay_schema.py`가 같은지 확인).
- 순서: 인프라 `make db-replay-init`(`WATT_REPLAY_MODE=on`, `watt_replay` 계정·빈 `replay` 스키마) → `watt_replay`로 `psql "$WATT_REPLAY_DATABASE_URL" -X -f data/db/admin/replay_schema.sql`(관리자로 돌릴 때는 맨 앞에 `SET ROLE watt_replay;`, 아니면 거부) → `make smoke`(권한 점검 on) → CLI `reset`·`advance`.
- 표 주인은 `watt_replay`. `watt_app`·`watt_readonly`에는 스키마 USAGE와 `replay.v_*` 뷰 SELECT만 준다. 뷰는 현재 세대·공개 상한 이하만 보여 준다. 원본 표·함수 권한은 없고, 함수(`request_step`)는 만들지 않는다.
- 진행·초기화는 advisory lock 87001402를 기다리지 않고 잡는다(사용 중이면 종료코드 3). 적재·활성화(87001401)와 서로 막지 않는다.
- 자료 행은 `replay.published_days`를 외래 키로 가진다. 공개하지 않은 날짜의 행은 넣을 수 없다.
- 알림 유형 제약 `alerts_type_check`는 5유형(`MISSING_ROW`·`ZERO_GEN`·`CAPACITY_CHANGE`·`UNIT_CORRECTED`·`LOW_EFFICIENCY`)이다. 이미 설치한 DB에서 이 파일을 다시 실행하면 제약을 지우고 새 목록으로 다시 만든다(파일 전체가 `BEGIN`~`COMMIT` 한 트랜잭션이라 중간에 실패해도 제약 없는 상태로 남지 않음). 다시 실행하는 동안 `replay.alerts`에 잠깐 ACCESS EXCLUSIVE 잠금이 걸리므로 `advance` 중에는 실행하지 않는다.
- 로컬 검증: `data/db/scripts/replay_pg16_check.sh [제공 폴더]`(임시 PostgreSQL 16 컨테이너, `test_replay_db.py` 9개 + 권한 점검 on + 잘못 준 권한 감지).
