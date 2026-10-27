# DB 스키마 이름 전환: `evidence` → `metadata`

- 작성: 2026-10-26. 작업 브랜치 `work/data-db-schema-metadata`. 결정 기록 [DEC-20261026-05](../../../docs/decisions/legacy/DEC-20261026-05-DB스키마-metadata-이름변경.md)(제안, 담당자 승인 대기).
- 상태: 코드 변경 완료 / 임시 PostgreSQL 16 검증 완료(로컬) / 담당자 승인 대기 / `main` 미반영 / **공용·운영 서버 적용 안 함**.
- 후속 보완(2026-10-26, 브랜치 `work/data-db-schema-metadata-followup`): DB 테스트의 `EVIDENCE_RESULTS` 오류 처리, PG16 스크립트의 `DB_PY` 통일, 진입점별 상태·종료코드 표(5절), `load_id` 경우 A·B·C(4절). 전환 SQL(`run.sql`·`inspect.sql`·진입 파일)은 바꾸지 않았다.
- 이 폴더의 SQL은 공용·운영 서버에서 실행한 적이 없다. 서버 실행은 승인 뒤 서버 담당이 한다.
- 대상 독자: 서버 담당(전환 실행), 데이터 담당(검토), 리뷰어.

## 1. 이름 대응표

| 구분 | 이전 | 지금 | 결정 |
|---|---|---|---|
| 근거 생성 코드·산출물 폴더 | `EVIDENCE/` | `METADATA/` | [DEC-20261025-04](../../../docs/decisions/legacy/DEC-20261025-04-근거폴더-METADATA-이동.md)(폴더 이동) |
| 근거 3개 표의 DB 스키마 | `evidence` | `metadata` | DEC-20261026-05(이번) |
| 표 | `evidence.facility_crosswalk`, `evidence.gen_evidence_daily`, `evidence.capacity_history` | `metadata.` + 같은 표 이름 | 〃 |
| 조회 인덱스 | `evidence_<표>_lookup` | `metadata_<표>_lookup` | 〃(새 `load.sql`이 만드는 이름과 맞춤) |
| 기본 키·외래 키 제약 이름 | `<표>_pkey`, `<표>_load_id_fkey` | 같음 | 스키마 이름이 들어가지 않음 |
| 조회 코드 | `repository.py`가 `evidence.*`를 읽음 | `metadata.*`를 읽음 | 〃 |
| 응답 API(`data/evidence/ALERT_API.md`) | — | 바뀌지 않음 | 필드·`build_id`·자료형·순서 그대로 |

## 2. 그대로 두는 `evidence` 이름

문자열을 전역 치환하지 않았다. 아래는 역할을 확인하고 일부러 남긴 것이다.

| 이름 | 역할 | 남긴 이유 |
|---|---|---|
| 평가 응답 JSON의 `evidence` 필드, 06 스키마 `evidence.source_file` | 채점 답변 계약(제공사 스키마) | DB 스키마와 무관. 바꾸면 채점 계약이 깨짐 |
| `evidence_build_id`(`pipeline.loads`·`gen_evidence_daily`·`alerts` 열, 응답 `build_id`) | 근거 생성 실행 ID | 이름·의미·값 모두 그대로(`20261021T063836Z-3672598b`) |
| 표·열 이름(`gen_evidence_daily`, `provided_status` 등) | 적재 표 구조 | 이번 범위는 스키마 이름만 |
| 산출물 파일 이름(`gen_evidence_daily.jsonl` 등), `build_evidence.py` | 근거 산출물 | 파일 이름이 `load_id` manifest에 들어감 |
| `etl.py --evidence`, 환경변수 `EVIDENCE_RESULTS` | 근거 입력 폴더 지정 | 실행 명령·각자 설정 호환 |
| `mapping.json`의 `area: "evidence"` | **입력 폴더 구분**(DB 목적지 아님) | `etl.py`가 `area`로 `--provided`·`--evidence` 폴더를 고르고 manifest에 남긴다. 목적지가 `monitoring`인 `alerts.json`도 `evidence`다. 바꾸면 manifest·`load_id`만 더 바뀐다 |
| `etl.py` 첫머리 주석의 `EVIDENCE/results/build_info.json` | 설명 주석 | 폴더 이동 범위의 주석이라 이번에 고치지 않았다. `etl.py`가 이번에 이미 바뀌므로 함께 고치면 `load_id` 변경이 한 번으로 끝난다(DEC-05 결정 사항) |
| `provided`·`monitoring`·`pipeline` 스키마 | 다른 DB 스키마 | 범위 밖 |
| `data/db/HANDOVER.md`, `data/db/validation_sample.json`, `data/db/results/pg16_check.log`, `work/data-metadata` 브랜치 검증 로그 | 과거 인계·실행 기록 | 소급 수정하지 않음 |

## 3. `METADATA/` 폴더와 `metadata` 스키마

- `data/evidence/results/`는 근거 산출물 **파일**(적재 입력)이다. `metadata` 스키마는 그중 `facility_crosswalk.csv`·`gen_evidence_daily.jsonl`·`capacity_history.csv`를 적재한 **DB 표**의 자리다.
- 1:1 대응이 아니다. 같은 폴더의 `alerts.json`은 `monitoring.alerts`·`monitoring.alert_dates`로, `build_info.json`은 `pipeline.loads.source_build_info`로 들어간다.
- 폴더 이동은 `load_id`를 바꾸지 않았다(경로는 계산에 들어가지 않음). 스키마 이름 변경은 `etl.py`·`mapping.json` 바이트를 바꾸므로 같은 입력에서 새 `load_id`가 나온다(4절).

## 4. `load_id`·`evidence_build_id`와 적재 이력

2026-10-26 후속 보완에서 경우 A·B·C로 나눠 다시 썼다. 값은 검증 로그(`data/db/results/schema_rename_20261026/pg16_schema_rename_00132b0.log` 0단계)와 현재 파일 해시에서 옮겼다.

`load_id`는 `etl.py`의 `load_inputs`가 `VERSION`(`watt-pg-v2`), `mapping.json` SHA-256, `etl.py` SHA-256, 입력 manifest(파일 이름·SHA-256·행 수·품질 통계)를 묶어 SHA-256으로 계산한다. 폴더 경로는 들어가지 않는다.

| 코드 | `etl.py` SHA-256 | `mapping.json` SHA-256 | 같은 입력(원본 00~04 + `data/evidence/results`)의 `load_id` |
|---|---|---|---|
| 이전 코드(`evidence` 스키마, `43b0aa5`) | `31949aa004414d7fd92693afca4f93e6c64e2221efd046316bea929c94578db7` | `31d0bb78044aee152be16b6284bc55425534305a15a0df767d2c466e77e8a968` | `e222da1415f45cacfac6731ba90a1f90577c0a7fc36a4e645efbba1ff3270556` |
| 새 코드(`metadata` 스키마) | `f07f493fbd4e6bd6eab2b7e3912ad8b1f51e532543f57ef0b647f57075bad466` | `22d530c550d0e79755e378bc216d5671e3b6452f8858989c1e7aa23c98e8083c` | `32071b574affee2f565950df7395c2dcdd111f30f19e8f1b1f3b64e29fadf9fc` |

`evidence_build_id` `20261021T063836Z-3672598b`는 그대로다. ETL은 이 값을 `data/evidence/results/build_info.json`의 `build_id`에서 읽는다. 이 파일은 바이트가 같다(SHA-256 `c6fa0a1a447f795a566c6ce1d5ed36b22781149c5913c9d9ed8633525d59d4c7`, 폴더 이동 전후 같음, 근거 재생성 없음). 임시 DB 검증에서 두 코드의 ETL 출력도 같은 값이었다.

기존 ID를 새 ID로 덮어쓰거나 해시 계산을 바꿔 ID를 고정하지 않는다.

### A. 기존 DB의 스키마 이름만 전환(권장)

- 기존 `load_id` `e222da1415f45cacfac6731ba90a1f90577c0a7fc36a4e645efbba1ff3270556`와 그 `pipeline.loads` 행(상태, 검토 표시, `manifest`, `created_at`)은 그대로다. 이름 변경은 행을 복사·삭제하지 않는다(임시 DB: 전환 전후 모든 표의 행 내용 md5, 표·인덱스 OID가 같음).
- 서비스 포인터(`pipeline.active_load`)도 그대로 이 `load_id`를 가리킨다.
- **스키마 전환에 재적재는 필요 없다.** 전환 뒤 새 코드가 서비스 경로(`get_active_load`, `require_reviewed=True`)로 이 적재를 조회했고 138사례가 파일 기반 결과와 같았다.
- 이 경우 ETL을 다시 돌리지 않는다. 확인은 `precheck.sql` 판정 `DONE`, `verify.sql -v load_id=<위 load_id>`, 조회 샘플로 한다. 새 코드로 ETL을 돌리면 `32071b574affee2f565950df7395c2dcdd111f30f19e8f1b1f3b64e29fadf9fc`이 나와 `data/db/HANDOVER.md` 4절 2단계("인계 값과 다르면 적재하지 않음")와 맞지 않는데, 그 단계는 이 경우의 절차가 아니다.

### B. 새 코드로 신규 설치·적재

- 빈 DB에 새 코드의 `load.sql`을 적재하면, 같은 입력일 때 `load_id`는 새 코드가 계산한 `32071b574affee2f565950df7395c2dcdd111f30f19e8f1b1f3b64e29fadf9fc`이다.
- 적재 직후 상태는 `VALIDATED`·`UNREVIEWED`이고 서비스 포인터는 없다. `REVIEWED` 지정과 `activate.sql` 활성화는 검토 뒤 따로 한다(`data/db/HANDOVER.md` 4절 6~8단계와 같은 순서).
- 이 경우 인계 대조값은 `32071b574affee2f565950df7395c2dcdd111f30f19e8f1b1f3b64e29fadf9fc`이다. 새 코드 기준 인계 ID를 공식 기록으로 둘지는 DEC-05 결정 사항이다.

### C. 기존 DB를 전환한 뒤 새 코드로 ETL 실행

- `etl.py`·`mapping.json` 바이트가 바뀌었으므로 같은 입력이어도 새 `load_id` `32071b574affee2f565950df7395c2dcdd111f30f19e8f1b1f3b64e29fadf9fc`이 계산된다.
- `load.sql`은 `pipeline.loads`에 새 행을 `UNREVIEWED`·`LOADING`으로 넣고, 행 수·행 해시를 확인한 뒤 `VALIDATED`로 바꾼다. 근거 표에는 새 `load_id`로 같은 내용의 행이 한 벌 더 들어간다(임시 DB: 두 적재 모두 근거 일별 6,516행).
- 기존 적재(`e222da14…`)의 행·검토 표시·서비스 포인터는 그대로다. 새 적재로 바꾸려면 검토 → `REVIEWED` → `activate.sql`을 따로 한다.
- 같은 새 `load.sql`을 다시 돌려도 바뀌지 않는다. `pipeline.loads`와 각 표의 `INSERT ... ON CONFLICT DO NOTHING`, 행 수·행 해시 재확인 때문이다(임시 DB: 전후 모든 표 지문 같음). 조회 인덱스도 중복 생성되지 않는다(전환 때 인덱스 이름을 `metadata_*_lookup`으로 바꾸기 때문).
- 이 실행은 필수가 아니다. 저장 공간과 검토 부담이 늘어나므로 새 적재가 필요할 때만 한다.

공통: 전환 뒤 이전 코드로 ETL을 돌리지 않는다. `evidence` 스키마가 다시 생겨 두 스키마가 함께 있게 되고(임시 DB에서 재현), 이후 전환·되돌리기가 모두 `CONFLICT`로 멈춘다.

## 5. 파일과 판정

| 파일 | 하는 일 |
|---|---|
| `precheck.sql` | 읽기 전용 사전 점검(`evidence` → `metadata`) |
| `apply.sql` | 적용. `READY`일 때만 바꾼다 |
| `rollback_precheck.sql` | 읽기 전용 역방향 점검(`metadata` → `evidence`) |
| `rollback.sql` | 역방향 적용 |
| `run.sql`, `inspect.sql` | 공통 절차·점검(직접 실행하지 않음) |

모두 `psql "$DATABASE_URL" -X -f <파일>`로 실행한다. psql 10 이상이 필요하다. **적용할 계정(스키마·표 소유 계정)으로** 점검해야 권한 판정이 맞다. 판정은 `pg_catalog`로 해서 읽기 권한에 따라 결과가 달라지지 않는다.

진입점별 상태와 종료코드(2026-10-26 후속 보완에서 진입점별로 나눠 다시 썼다. 동작은 바꾸지 않았다). 아래 값은 임시 PostgreSQL 16에서 8개 고정 상태 × 4개 진입점 32건으로 확인했다(`data/db/scripts/pg16_schema_rename_check.sh` 11단계).

**5.1 점검 파일(`precheck.sql`, `rollback_precheck.sql`)**: READ ONLY 트랜잭션. 판정과 관계없이 종료코드 0이고 아무것도 바꾸지 않는다. 0은 "점검을 마쳤다"는 뜻이지 "적용해도 된다"는 뜻이 아니다. 판정은 출력의 `== 판정:` 줄로 읽는다.

| 상태 | 의미 | 변경 | 종료코드 | 호출자가 할 일 |
|---|---|---|---|---|
| `READY` | 옮길 스키마(src)만 있고 지원 구조, 차단 항목 없음 | 없음 | 0 | 점검 시간에 같은 계정으로 적용 파일 실행 |
| `DONE` | 새 이름(dst)만 있고 지원 구조. 이미 전환됐거나 처음부터 dst로 설치됨 | 없음 | 0 | 할 일 없음. 배포된 조회 코드가 dst를 읽는 판인지 확인 |
| `BLOCKED` | src만 있지만 차단 항목 있음 | 없음 | 0 | `[BLOCK]` 항목을 해결하거나 처리 방법을 정한 뒤 다시 점검 |
| `DST_UNSUPPORTED` | dst만 있는데 지원 구조가 아님(다른 용도의 같은 이름일 수 있음) | 없음 | 0 | dst 스키마 용도를 담당자가 확인 |
| `CONFLICT` | 두 스키마가 모두 있음 | 없음 | 0 | 진단(`rows`, `same_load_in_both`)을 보고 담당자가 처리 방법 결정. 자동 병합·삭제 없음 |
| `EMPTY` | 두 스키마와 적재 기록이 모두 없음 | 없음 | 0 | 전환 대상 아님. 신규 설치(6절) |
| `MISSING` | 적재 기록은 있는데 두 스키마가 모두 없음 | 없음 | 0 | 수동 변경·삭제 여부를 담당자가 확인 |

**5.2 적용 파일(`apply.sql`, `rollback.sql`)**: 한 트랜잭션.

| 상태 | 의미 | 변경 | 종료코드 | 호출자가 할 일 |
|---|---|---|---|---|
| `READY`(확인 필요 0건, 또는 `-v review_ok=<건수>`) | 위와 같음 | 스키마·조회 인덱스 3개 이름 변경 후 COMMIT | 0 | 맞는 조회 코드 배포 후 확인(7·8절) |
| `READY` + 확인 필요(`[REVIEW]`) 미확인 | 함수 본문에 옛 이름 단어(동적 SQL 후보) | 없음 | 3 | 내용을 확인하고 `-v review_ok=<건수>`로 다시 실행 |
| `DONE` | 위와 같음 | 없음 | 0 | 할 일 없음(재실행 안전) |
| `BLOCKED`, `DST_UNSUPPORTED`, `CONFLICT`, `EMPTY`, `MISSING` | 위와 같음 | 없음 | 3 | 5.1 표의 조치 |
| 사후 확인 실패 | 이름 변경 뒤 재판정이 `DONE`이 아니거나 OID·적재별 행 수가 다름 | 없음(전체 롤백) | 3 | 출력 확인, 담당자 판단 |

**5.3 오류 처리**
- 진입 파일 4개가 맨 앞에서 `ON_ERROR_STOP`을 켠다. 포함 파일(`\ir`) 안에서만 켜면 psql이 바깥 파일을 계속 실행하고 0을 낸다. `data/db/test_migration_sql.py`가 진입 파일을 확인한다.
- SQL 오류(차단 판정의 `RAISE`, `lock_timeout` 10초 초과 등)는 psql 종료코드 3이다. 열린 트랜잭션은 COMMIT되지 않는다.
- 접속이 끊기면 psql 종료코드 2다. COMMIT 전이면 서버가 롤백한다(임시 DB에서 이름 변경 뒤 연결 끊김을 주입해 확인).
- `run.sql`을 변수 없이 직접 실행하면 종료코드 3, 변경 없음.
- 위 실패 경우 모두 임시 DB에서 구조·데이터 지문이 그대로였다.

**`DONE`의 범위**: dst 스키마의 근거 3개 표 구조(열·순서·자료형·NOT NULL·기본값 없음, 기본 키, `pipeline.loads` 외래 키, 조회 인덱스 이름), 스키마 안 다른 객체 없음, 외부 의존 없음, 적재별 행 수 = manifest, `pipeline.loads` 지원 구조·전부 `VALIDATED`, v1 표 없음을 모두 확인해야 `DONE`이다. 이름만으로는 `DONE`이 되지 않는다. 다만 함수 본문·설정의 옛 이름 문자열과 적용 권한은 src가 있을 때(전환 전)만 본다.

**지원 구조**: `etl.py`·`mapping.json`이 만드는 근거 3개 표만 있고(열 이름·순서·자료형·NOT NULL·기본값 없음, 기본 키 `(load_id, row_key)`, `pipeline.loads(load_id)` 외래 키, 조회 인덱스 `<스키마>_<표>_lookup`), 적재마다 행 수가 `pipeline.loads.manifest`의 행 수와 같은 상태. 이름만 같다고 `DONE`으로 보지 않는다.

차단 항목(`[BLOCK]`)과 확인 필요 항목(`[REVIEW]`):

| 코드 | 뜻 | 처리 |
|---|---|---|
| `column_mismatch`, `constraint_mismatch`, `index_mismatch`, `missing_table` | 표 구조가 지원 구조와 다름 | 담당자 확인. 이 도구는 구조를 고치지 않는다 |
| `unexpected_relation`, `unexpected_object` | 스키마 안에 다른 표·뷰·인덱스·함수·형식·트리거·정책 등 | 용도 확인. 함께 옮겨도 되는지 판단 |
| `external_dependency` | 다른 스키마의 뷰·외래 키·SQL 본문 함수·열 형식이 이 표에 의존 | 의존 객체 담당자와 처리 결정 |
| `routine_reference`, `routine_setting`, `role_db_setting` | 함수 본문의 `evidence.` 참조, 함수·역할·DB 설정(`search_path` 등)에 옛 이름 | 이름 변경 뒤 깨지므로 먼저 정리 |
| `routine_mention`(REVIEW) | 함수 본문에 단어 `evidence`(동적 SQL일 수 있음) | 내용을 확인했으면 `-v review_ok=<건수>`를 붙여 적용 |
| `v1_structure` | `pipeline.builds` 등 v1 표 | 이번 이름 변경과 섞지 않는다. `check_existing_schema.sql`로 따로 판단 |
| `pipeline_loads`, `load_status`, `row_count_mismatch`, `no_select_privilege` | 적재 기록이 없거나, 검증 전 적재가 있거나, 행 수가 manifest와 다르거나, 대조할 권한이 없음 | 불완전 적재·수동 변경 여부 확인 |
| `privilege` | 적용 계정이 스키마·표 소유자가 아니거나 DB CREATE 권한이 없음 | 소유 계정으로 다시 실행 |

## 6. 신규 설치

기존 `evidence` 스키마가 없는 DB는 전환이 필요 없다. 순서는 `data/db/HANDOVER.md` 4절과 같고 스키마 이름만 `metadata`다.

1. `psql "$DATABASE_URL" -X -f data/db/check_existing_schema.sql` — 모든 표가 "없음 — v2 적재 시 새로 생성" 또는 "v2 구조와 일치". "이전 스키마 이름(evidence)"이 보이면 7절로 간다.
2. `uv run python data/db/etl.py --provided '<원본 00~04>' --evidence data/evidence/results --output data/db/out --emit-sql`
3. 앱 계정 권한을 쓰려면 `load.sql` 전에 적재 계정으로 스키마를 먼저 만들고 기본 권한을 준다(아래). `load.sql`은 스키마와 표를 한 트랜잭션에서 만들기 때문이다.
   ```sql
   CREATE SCHEMA IF NOT EXISTS metadata;
   ALTER DEFAULT PRIVILEGES FOR ROLE <적재 계정> IN SCHEMA metadata GRANT SELECT ON TABLES TO <앱 계정>;
   GRANT USAGE ON SCHEMA metadata TO <앱 계정>;
   ```
   (`pipeline`·`provided`·`monitoring`도 같은 방식. 근거: `work/data-metadata:data/db/HANDOVER.metadata.v3.draft.md` 6절의 로컬 확인)
4. `psql "$DATABASE_URL" -X -f data/db/out/load.sql` → `verify.sql` → 검토 → `REVIEWED` → `activate.sql`
5. 확인: `precheck.sql` 판정 `DONE`

## 7. 기존 DB 전환(서버 담당, 승인 뒤)

코드와 스키마가 짝이 맞지 않으면 조회가 모두 실패한다(임시 DB: 전환 후 이전 코드 138사례 모두 오류). 그래서 점검 시간에 스키마와 조회 코드를 함께 바꾼다.

0. **준비**: DEC-05 승인, 인프라 PostgreSQL 16 환경에서 `data/db/scripts/pg16_schema_rename_check.sh` 재실행(권장), DB 백업(예: `pg_dump -Fc`), 이전 코드 이미지 보관, 점검 시간 공지.
1. **사전 점검**(읽기 전용, 서비스 중에도 가능): 적용할 계정으로 `psql "$DATABASE_URL" -X -f data/db/migrations/20261026_schema_evidence_to_metadata/precheck.sql`. 판정 `READY`를 확인하고 출력 전체를 기록에 붙인다. `check_existing_schema.sql`에서는 근거 3개 표가 "이전 스키마 이름(evidence) — 구조 일치, 전환 대상"으로 나와야 한다.
2. **서비스 중단**: 신규 요청 차단, worker 정지, 진행 중 요청 종료 확인. 적용은 근거 3개 표를 `ACCESS EXCLUSIVE`로 잠그며, 10초 안에 잠그지 못하면 변경 없이 끝난다.
3. **적용**: `psql "$DATABASE_URL" -X -f data/db/migrations/20261026_schema_evidence_to_metadata/apply.sql`. 마지막 줄 `== 완료(COMMIT)`와 종료코드 0을 확인한다. 오류로 끝나면 DB는 그대로이므로 이전 코드로 재개한다.
4. **새 조회 코드 배포**(`repository.py`가 `metadata.*`를 읽는 판).
5. **확인**: `precheck.sql` 판정 `DONE` → `verify.sql -v load_id=<활성 load_id>`의 "0행이어야 함" 4개가 0행 → 앱 계정·서비스 기본 조건(`get_active_load`, `require_reviewed=True`)으로 목록·상세·기간·설비 대조 샘플이 파일 기반과 같은지. 전체 비교는 `data/db/scripts/query_snapshot.py --mode db --active`와 `--mode file` 결과를 바이트 비교한다.
6. **재개**. 문제가 있으면 8절로 되돌린다.

## 8. 되돌리기

적용 조건:
- `rollback_precheck.sql` 판정이 `READY`(=`metadata`만 있고 지원 구조).
- `evidence` 스키마가 다시 생기지 않았을 것. 이전 코드로 ETL을 돌려 다시 생겼다면 `CONFLICT`로 멈추며, 처리는 담당자가 정한다.
- 이전 조회 코드(`evidence.*`) 재배포를 함께 한다.
- 전환 뒤 생긴 적재(예: `32071b57…`)도 함께 `evidence`로 돌아가며, 이전 코드로 조회된다(임시 DB 확인). `pipeline.loads`·`active_load`는 그대로다.

순서: 서비스 중단 → `rollback_precheck.sql`(`READY`) → `rollback.sql`(`== 완료(COMMIT)`) → 이전 코드 배포 → `rollback_precheck.sql`이 `DONE`, 서비스 조회 확인 → 재개. `rollback.sql` 재실행은 변경 없이 종료코드 0이다.

## 9. 임시 PostgreSQL 16 검증(로컬)

```bash
data/db/scripts/pg16_schema_rename_check.sh '<원본 00~04 폴더>' [data/evidence/results] [로그 경로]
```

- docker `postgres:16` 임시 컨테이너(127.0.0.1 임의 포트, 끝나면 삭제). 공용·운영 DB에 연결하지 않는다.
- psycopg가 있는 Python: 환경변수 `DB_PY`(미설정이면 기존 기본값 `data/db/.venv/bin/python`). `pg16_check.sh`도 같은 규칙이다(`data/db/scripts/db_python.sh`, 2026-10-26 후속 보완). 상대 경로는 현재 작업 디렉터리 기준이고 경로 안 공백을 지원한다. 빈 값·공백, 없는 경로, 폴더·실행 불가 파일, psycopg를 불러올 수 없는 Python이면 로그·컨테이너를 만들기 전에 종료코드 2로 멈추고 준비 방법을 출력한다. 스크립트는 패키지를 설치하거나 네트워크에 접속하지 않는다.
- `data/db/.venv`를 저장소 안에 두면 `preflight` 누출 검사가 그 안의 라이브러리 소스(`.py`)까지 읽어 실패할 수 있다(재현 로그 `data/db/results/schema_rename_20261026/preflight_3ee6c23_dbvenv_in_repo.log`). 검사 범위는 바꾸지 않았으므로 저장소 밖 venv를 `DB_PY`로 쓴다. 이미 `data/db/.venv`가 있으면 지우지 않아도 되지만, `preflight`는 그 venv가 없는 작업 트리(별도 클론·worktree)에서 돌리거나 venv를 저장소 밖으로 옮긴 뒤 돌린다.
- 이전 코드는 git의 `LEGACY_REF`(기본 `43b0aa5`)에서 꺼내고, 그 `etl.py`·`mapping.json` 해시가 `data/db/HANDOVER.md` 값과 같아야 진행한다.

시험 범위와 결과는 [DEC-20261026-05](../../../docs/decisions/legacy/DEC-20261026-05-DB스키마-metadata-이름변경.md) "검증"과 로그(`data/db/results/schema_rename_20261026/`, 후속 보완은 `data/db/results/schema_followup_20261026/`)에 있다.

## 10. 실행하지 않은 것

- 공용·운영 서버 DB 접속, 사전 점검, 적용(지시 범위 밖)
- 인프라가 승인한 PostgreSQL 16 환경에서의 재현
- 실제 백엔드·worker·앱 계정과 함께 한 전환, 응답 시간 측정
- 백업·복구 리허설
- PostgreSQL 16 외 버전(시험은 16.15만)

## 11. 기존 작업(`work/data-metadata`)과의 관계

- 재사용: `85013e4`의 코드 8개 파일(스키마 한정 이름 변경). 이 브랜치 커밋 `5351adc`(`cherry-pick`, 결과 바이트 같음).
- 다른 점: 그 브랜치 인계 초안 7절은 같은 DB에 metadata 버전을 새로 적재(`32071b57…`)하고 서비스 포인터를 바꾸는 방식이라, 새 코드로 과거 `e222da14…`를 상세 조회하면 실패했다(초안 4.5절). 이번 방식은 스키마 이름을 바꿔 모든 적재를 한 스키마로 옮기므로 그 문제가 생기지 않는다(전환 뒤 `e222da14…` 서비스 경로 138사례 일치).
- 그대로 남은 과제(초안 기준): DB 원문 변조 검출(4.4절), 적재 계정 소유·권한 순서(6절), 롤백 판단의 응답 지연 기준(8절).
