# DEC-20261026-05 — DB 스키마 이름 `evidence` → `metadata`
- 상태: **적용**(2026-10-26, 저장소 기준. `main` 반영: PR #9 병합 커밋 `ba166f8a489012279119027f10b2ffb1d2ec887a`). 경과: 데이터 결정 리드(어채은) 지시로 구현·임시 DB 검증(2026-10-26) → 이름 범위 B안(사용자 결정) → 인프라 결정 리드(양세윤) 구두 확인: 사용자가 전달함(2026-10-26). 확인 시각·발언 내용은 기록이 없어 적지 않음 → `main` 반영. **공용·운영 서버 적용 없음**(통합 서버를 아직 띄우지 않음, `docs/인프라/DB_접속_안내.md`)
- 제안자 / Jira 일감: 어채은(`EOCHAEEUN`) / 미정
- 작성일: 2026-10-26
- 관련 이슈 / 작업 문서: 작업 브랜치 `work/data-db-schema-metadata`, 실행 안내 [`DB/migrations/20261026_schema_evidence_to_metadata/README.md`](../../DB/migrations/20261026_schema_evidence_to_metadata/README.md), 선행 [DEC-20261025-04](DEC-20261025-04-근거폴더-METADATA-이동.md)(폴더 이동), 재사용한 이전 작업 `work/data-metadata` `85013e4`
- 영향을 받는 분야·작업자: 데이터(적재 코드·검증), 인프라(서버 DB 전환·계정·배포 순서, 공용 계약인 DB 스키마). LLM·UI는 응답 계약이 그대로라 참고

## 인계 요약

| 항목 | 내용 |
|---|---|
| 담당자 | 어채은(데이터 결정 리드, `CONTRIBUTING.md` 브랜치 표, 이번 변경 지시). 커밋 작성자 `EOCHAEEUN` |
| 작업 브랜치 | `work/data-db-schema-metadata-followup`(최신. `work/data-db-schema-metadata` `09bc3e9` 위에 후속 보완 커밋을 더한 브랜치). 처음 작업은 `work/data-db-schema-metadata`. 두 브랜치 모두 PR #9로 `main`에 포함됐고 2026-10-26 삭제 |
| 담당 범위 | PostgreSQL 근거 3개 표의 스키마 이름 `evidence` → `metadata`: `CREATE SCHEMA`·스키마 한정 참조(`etl.py`·`mapping.json`·`schema.sql`·`repository.py`·`verify.sql`·`check_existing_schema.sql`·`pg16_check.sh`·`test_dataset.py`), 기존 DB 전환·되돌리기 SQL, 임시 PG16 검증 도구, 현재 안내 문서. 범위 밖: 응답 JSON `evidence` 필드, `evidence_build_id`, 표·열·파일 이름, `--evidence`·`EVIDENCE_RESULTS`, 계산·알림 판정, 다른 스키마, 서버 DB 작업 |
| 작업 기준 커밋 | 처음 작업 `43b0aa5d740d17e0aeebd21f2506f613d2e3c960`(`work/data-evidence-to-metadata` HEAD = 통합 기준 `f663ef6`(main `fdd7ce0` + #5·#7·#6·#1·#2 로컬 `merge --no-ff`) + 폴더 이동 커밋. 승인·`main` 반영 아님). 후속 보완 `09bc3e922d6a4792cb29beab80da21c34d223b9f` |
| 검증 대상 코드 커밋 | `dfd2b6107d2f41551ef4e9bbf300817c034734b0`(후속 보완 뒤 최종 코드). 처음 작업의 검증 대상은 `00132b0c86b2bfec1b2a3a8efd23b9f7a4f3981a`. 그 뒤 커밋은 검증 로그·문서만 바꾼다 |
| 현재 변경 내용 | 처음 작업: `5351adc` 이전 작업 코드 재사용(`85013e4` cherry-pick), `476ed8b` 전환·되돌리기 SQL과 구조 대조 보완·단위 테스트, `3ee6c23` 임시 PG16 검증 스크립트·조회 스냅숏 도구, `993a1fd` 검증 스크립트의 저장소 밖 Python 지정, `00132b0` 충돌 진단 보완, `4f765ad` 검증 로그, `09bc3e9` 문서. 후속 보완: `c4dc233` `EVIDENCE_RESULTS` 오류 처리, `ad800ac` PG16 스크립트 `DB_PY` 통일, `48b58af`·`dfd2b61` 상태 × 진입점 종료코드 행렬과 변경 판단 보강, 이후 검증 로그·문서 커밋 |
| 검증 명령·결과·근거 | 아래 "검증"과 "후속 보완". 로그 원본은 [`DB/results/schema_rename_20261026/`](../../DB/results/schema_rename_20261026/README.md), 후속은 [`DB/results/schema_followup_20261026/`](../../DB/results/schema_followup_20261026/README.md) |
| 미실행 검증과 이유 | 공용·운영 서버 접속·점검·적용(지시 범위 밖), 인프라 PG16 환경(미준비), 실제 백엔드·worker 전환·응답 시간(서버 없음), 백업·복구 리허설, PostgreSQL 16.15 외 버전 |
| 의존 사항·결정 대기 | 채택(아래 "결정할 것" 1)은 인프라 결정 리드 구두 확인(사용자 전달, 2026-10-26). "결정할 것" 2~5는 따로 확인한 기록이 없다. DEC-04와 PR #1~#7은 `main`에 병합됨 |
| 다음 작업 순서 | 1)~4)는 PR #9로 끝남. 남은 일: 옛 코드(`evidence` 스키마)로 적재한 DB가 있으면 서버 담당이 실행 안내 7절대로 전환한다. 통합 서버는 아직 띄우지 않았다 |
| 관련 PR | 없음(생성 보류). **정정(2026-10-26 후속 보완)**: 이전 문구 "`work/data-evidence-to-metadata` 대상 PR은 그 브랜치가 승인 대기라 만들지 않았다"는 이유가 불충분했다. PR을 만드는 것만으로는 base 브랜치 내용이 바뀌지 않고, 병합할 때 대상 브랜치에 반영된다. 보류한 이유: ① 선행 변경(PR #1~#7, 폴더 이동 DEC-04)이 아직 `main`에 병합되지 않아 `main` 대상 PR이면 그 변경이 diff에 섞인다 ② 폴더 이동 브랜치를 base로 쌓으면 diff는 이 변경만 남지만, 병합 순서(DEC-04 → DEC-05)와 선행 브랜치가 바뀔 때의 재정렬을 먼저 정해야 한다 ③ DEC-05가 결정 대기다. 이번에도 PR 생성·base 변경·병합은 하지 않았다 |
| 작업 상태 | 완료 |
| 원격 반영 상태 | push됨: `origin/work/data-db-schema-metadata`(`09bc3e9`), `origin/work/data-db-schema-metadata-followup`(2026-10-26). PR #9 병합 뒤 두 브랜치 삭제(2026-10-26) |
| 검증 상태 | 통과(로컬): 후속 최종 코드 `dfd2b61` 기준 임시 PG16 전환 검증(상태 × 진입점 32건 포함), 신규 설치 9단계(`DB_PY` 저장소 밖 Python·기본 `DB/.venv` 둘 다), DB 파일 테스트 34 통과(skip 7은 DB 계약 테스트로 미실행, 임시 PG16 9단계 안에서는 8/8 통과), `EVIDENCE_RESULTS` 경우별 종료코드, `preflight` `PREFLIGHT_OK`, 문서 검사. PR #9 통합 브랜치 `9595e0b`: `preflight` 232 통과, 문서 검사 오류 0, DB 테스트 42 통과·skip 7. 공용·운영 환경 검증 아님 |
| 통합 상태 | 병합됨(`main`, PR #9 병합 커밋 `ba166f8`) |
| 마지막 확인 시점 | 2026-10-26 14:15 KST, `main` `3a4d013`: `DB/schema.sql`이 `metadata` 스키마를 만든다. 표 `metadata.gen_evidence_daily`, 열 `evidence_build_id`, 환경변수 `EVIDENCE_RESULTS`는 그대로 |

## 결정이 필요한 이유

사용자(어채은)가 2026-10-26에 근거 폴더 이동(DEC-04)에 이어 PostgreSQL 스키마 이름도 `evidence` → `metadata`로 바꾸라고 지시했다. DB 스키마는 `CONTRIBUTING.md`의 공용 계약이라 구현 전에 이 결정로그에 남기고 영향 분야 결정 리드의 OK를 받는다. 이 문서는 승인 기록이 아니다.

**DEC-04와 승인 범위가 다르다.** DEC-04는 저장소 폴더 경로(`EVIDENCE/` → `METADATA/`)만 다루고 DB 스키마·SQL·`load_id`를 바꾸지 않았다. 이 결정은 DB 스키마 이름과 그에 따른 `load_id`·서버 전환 절차를 다룬다. 한쪽 승인이 다른 쪽 승인을 뜻하지 않는다.

## 범위

바꾸는 것: 근거 3개 표의 스키마 이름과 그것을 가리키는 코드·SQL·검사 도구·현재 안내. 이름 대응과 그대로 두는 이름(이유 포함)은 [실행 안내 1·2절](../../DB/migrations/20261026_schema_evidence_to_metadata/README.md)에 둔다.

`mapping.json`의 `area: "evidence"`는 DB 목적지 스키마가 아니라 입력 폴더 구분이다. `etl.py`가 `area`로 `--provided`·`--evidence` 폴더를 고르고 manifest에 기록하며, 목적지가 `monitoring`인 `alerts.json`도 `evidence`다. 그래서 유지한다.

## 선택지와 영향

| 선택지 | 내용 | 영향 |
|---|---|---|
| A. 스키마 이름 변경 마이그레이션(이 작업) | 기존 DB는 `ALTER SCHEMA evidence RENAME TO metadata` + 조회 인덱스 3개 이름 변경(한 트랜잭션, 사전 점검·사후 확인). 신규 DB는 새 코드가 바로 `metadata`로 만든다 | 재적재 없음. 기존 `load_id` `e222da14…`의 행이 그대로 옮겨져 새 코드로 조회된다. 점검 시간에 스키마와 조회 코드를 함께 바꿔야 한다 |
| B. 같은 DB에 metadata 버전을 새로 적재하고 포인터 전환(`work/data-metadata` 인계 초안 7절) | `32071b57…`을 따로 적재, `activate.sql`로 전환 | 전체 재적재, 두 스키마 공존. 새 코드가 과거 `e222da14…` 상세 조회에 실패(초안 4.5절) → 과거 조회 정책 필요 |
| C. DB 스키마는 `evidence` 유지 | 폴더 이름과 스키마 이름이 다름 | 변경 없음. 지시와 맞지 않음 |

A를 권한다. 인덱스 이름도 바꾸는 이유: 스키마 이름만 바꾸면 새 `load.sql`의 `CREATE INDEX IF NOT EXISTS "metadata_*_lookup"`이 같은 열에 인덱스를 하나 더 만든다(임시 PG16 대조 실험).

### 이전 작업의 백엔드 협의 항목(①~⑧)과의 관계

`work/data-metadata:DB/HANDOVER.metadata.v3.draft.md` 12절은 B(병행 적재) 기준이다. A를 채택하면 같은 DB 전환에서 다음과 같이 된다. 협의 결과를 대신하지 않는다.

| 항목 | A(이름 변경)에서 |
|---|---|
| ① 버전 식별, ② 과거 `load_id` 조회 | 같은 DB의 모든 적재가 한 스키마로 옮겨져 새 코드가 과거 `e222da14…`도 조회한다(임시 PG16, 서비스 경로 138사례). 별도 DB로 옮기는 경우는 해당 없음 |
| ③ 두 레이아웃 공존 | 전환·되돌리기 도구가 `CONFLICT`로 멈춘다(자동 선택·병합 없음). 서비스 조회 코드의 처리는 그대로 없음 |
| ④ 불완전 적재 | 전환 시점에는 적재별 행 수를 manifest와 대조해 멈춘다. 서비스 조회 중 검사는 그대로 없음 |
| ⑤ 권한 오류·표 없음 구분 | 그대로 남음(`repository.py` 미변경) |
| ⑥ 호환 조회 코드 선배포 | 점검 시간 방식에서는 필요 없음. 무중단을 원하면 그대로 남음 |
| ⑦ 앱 계정·서비스 조건 확인 | 임시 PG16에서 앱 계정·서비스 경로로 확인했다. 서버 확인은 남음 |
| ⑧ 롤백 조건·방법 | `rollback.sql`과 조건을 만들었다(임시 PG16 확인). 응답 지연 기준·결정권자는 남음 |

## 결정할 것

1. 이 스키마 이름 변경(A) 채택 여부 — 데이터·인프라 결정 리드
2. 서버 전환 일정·실행 담당·점검 시간·백업 방식 — 인프라
3. 새 코드 기준 인계 `load_id`: 새 DB 설치 시 `32071b57…`이 나온다. 기존 인계(`e222da14…`, `DB/HANDOVER.md`)를 유지한 DB는 전환만 하고 재적재하지 않는 것을 권한다 — 데이터·인프라. 경우별 정리(기존 DB 전환 / 새 코드 신규 설치 / 전환 뒤 새 코드 ETL)는 [실행 안내 4절](../../DB/migrations/20261026_schema_evidence_to_metadata/README.md)의 A·B·C에 있다
4. `etl.py` 첫머리 주석의 옛 폴더 경로(`EVIDENCE/results`)를 이번에 함께 고칠지. 고치면 `load_id`가 `32071b57…`에서 다시 바뀌지만, 나중에 따로 고치면 `load_id`가 한 번 더 바뀐다 — 데이터
5. `pg16_check.sh`가 요구하는 `DB/.venv` 위치와 누출 검사(`DB/` 아래 `.py` 전체 검사)의 충돌 처리(기존 문제, 아래) — 인프라·규칙 작성자. **2026-10-26 후속 보완**: 두 PG16 스크립트가 `DB_PY`(저장소 밖 Python)를 받게 했다(`DB/scripts/db_python.sh`, 미설정이면 기존 `DB/.venv`). 누출 검사 범위·예외는 바꾸지 않았다. 남은 결정: 팀 표준 venv 위치를 정할지(인프라 안내 5절의 "`DB/.venv`를 만드는 명령 [미정]"), `DB/.venv`가 이미 있는 PC의 처리 안내

## 검증 [2026-10-26, 로컬]

대상 코드 커밋 `00132b0c86b2bfec1b2a3a8efd23b9f7a4f3981a`. 임시 PostgreSQL 16.15(docker `postgres:16`), 127.0.0.1 임의 포트, 실행 뒤 삭제. 공용·운영 DB에 연결하지 않았다. 원본 00~04는 해시를 확인한 공급 패키지를 썼다.

| 확인 | 결과 |
|---|---|
| ETL(DB 연결 없음) | 이전 코드 `load_id` `e222da14…` 재현, 새 코드 `32071b57…`, `evidence_build_id` 같음. 생성 SQL은 스키마 이름·조회 인덱스 이름·`load_id` 외에 같음 |
| 신규 DB | `metadata`만 생성, 사전 점검 `DONE`(열·PK·FK·인덱스 지원 구조), 앱 계정 조회 가능·쓰기 거부, 새 코드 조회 138사례 = 파일 기반 |
| 신규 DB 9단계(`pg16_check.sh`) | 변조 적재 롤백, 최초 적재 행 수, `verify.sql` 기대값 9개, 재적재 불변, 변조 재적재 롤백, 검토 전 활성화 거부, 계약 테스트 8/8 통과 |
| 기존 DB 전환 | 이전 코드로 `e222da14…` 적재·`REVIEWED`·활성화한 DB에서 사전 점검 `READY`(실행 뒤 그대로) → 적용 `COMMIT`. 전후 구조(표·열·PK·FK·인덱스·소유자·권한·기본 권한)와 모든 표의 행 수·행 내용(`pipeline.loads`·`active_load` 포함) 같음. 전환 후 구조 = 신규 설치 구조 |
| 조회 동일성 | 알림 목록 필터 10종, 39건 상세·기간 7일·설비 대조, 두 알림 기간 1·3·31일, 오류 5종 = 138사례. 전환 전 이전 코드(서비스 경로) = 전환 후 새 코드(서비스 경로) = 파일 기반, 바이트 같음. 전환 후 이전 코드는 138사례 모두 오류 |
| 재실행 | 적용 재실행은 변경 없이 종료코드 0 |
| 전환 후 ETL 재실행 | 새 `load_id`가 별도 적재(`UNREVIEWED`)로 추가, `e222da14…`·포인터 그대로, 인덱스 중복 없음, 같은 `load.sql` 재실행 시 행 수·내용 불변, 새 적재 조회 = 파일 기반 |
| 두 스키마 공존 | 정방향·역방향 모두 `CONFLICT`, 종료코드 3, 구조·데이터 그대로 |
| 예상하지 못한 구조 19종 | 열 추가·자료형 변경·추가 인덱스·스키마 안 뷰·다른 스키마 뷰·외래 키 의존·함수 본문 참조·함수 설정·역할 설정·v1 표·행 손실·트리거·소유자 아닌 계정·지원 안 되는 `metadata`·빈 DB·적재 기록만 있음·`metadata` 행 손실·`metadata` 열 추가: 모두 변경 없이 종료코드 3. 동적 SQL 후보(REVIEW)는 확인 표시 없이는 중단 |
| 트랜잭션 실패 | 잠금 대기 초과, 이름 변경 뒤 사후 확인 실패(주입), 커밋 전 연결 끊김(주입): 모두 구조·데이터 그대로 |
| 되돌리기 | 전환·새 적재 뒤 DB에서 역방향 `READY` → 적용, 구조 = 전환 전 evidence 구조(인덱스 이름 포함), 이전 코드로 `e222da14…`(서비스 경로)와 새 적재 모두 조회 = 파일 기반, 재실행 변경 없음, 다시 정방향 전환 뒤 새 코드 조회 = 파일 기반 |
| DB 파일 테스트 | `python -m unittest discover -s DB -p 'test_*.py'` 34개: 27 통과, 7 skip(DB 계약 테스트, DB 연결 없음 → 미실행). 기준 `43b0aa5` 28개: 21 통과, 7 skip. 늘어난 6개는 `test_migration_sql.py` |
| `preflight` | `PREFLIGHT_OK`(pytest 196 통과, 공개 질문 20건, 누출 감사 통과, 지정 경로 크기 상한 적용). 기준 `43b0aa5`도 `PREFLIGHT_OK`(196). 신규 실패 없음 |
| 문서 검사 | `check_docs.py --strict` 결과는 통합현황 3절 "DB 스키마 이름 전환" |

상세 수치·로그 파일·SHA-256은 [`DB/results/schema_rename_20261026/README.md`](../../DB/results/schema_rename_20261026/README.md).

## 후속 보완 [2026-10-26, 로컬]

브랜치 `work/data-db-schema-metadata-followup`, 기준 `09bc3e9`, 최종 코드 `dfd2b61`. 전환 SQL(`run.sql`·`inspect.sql`·진입 파일)은 바꾸지 않았다. 로그: [`DB/results/schema_followup_20261026/`](../../DB/results/schema_followup_20261026/README.md).

| 항목 | 기존 문제 | 수정 | 실행 검증 | 남은 제한 |
|---|---|---|---|---|
| `EVIDENCE_RESULTS` | 잘못 명시해도(없는 경로·빈 값 등) DB 테스트가 11개를 건너뛰고 종료코드 0. DB 미설정이면 계약 테스트도 경로를 보지 않음(반입 `b1bcd17` 이후, 형제 브랜치 보고서 P2) | `c4dc233`: `DB/input_paths.py` 규칙. 명시하면 그 폴더만 쓰고 빈 값·공백, 없는 경로, 파일, 필수 파일 5개 누락이면 `setUpModule` 오류. 미설정이면 기본 경로, 기본 근거가 없으면 이유를 적고 건너뜀. DB 미설정 건너뜀은 그대로 | 경우별 실제 종료코드(잘못된 값 → 모듈 하나만 실행 시 5·전체 실행 시 1, 정상·공백 포함·상대 경로 → 0·11개 실행, 미설정+기본 근거 없음 → 0·이유 표시 skip, DB 미설정+잘못된 경로 → 실패). `DB/test_input_paths.py` 7개(수정 전 코드에서는 실패) | `WATT_POC_INPUT`을 잘못 명시해도 DB 데이터 테스트는 여전히 건너뜀(이번 범위 밖). `.env.example`의 `EVIDENCE_RESULTS=`처럼 빈 값으로 export하면 실패하므로 쓰지 않을 때는 unset |
| 마이그레이션 종료코드 | 진입점별 구분 없이 설명됨. 채팅 보고에 "READY 이외 3"과 "재실행 0"이 함께 있었음(재실행 = `DONE` → 0) | 동작은 그대로, 실행 안내 5절을 진입점별 표로 정리(문서만) | 8개 상태 × 4개 진입점 32건 + `run.sql` 직접 실행. 점검 파일은 모두 0·변경 없음, 적용 파일은 `READY` 0·이름 변경, `DONE` 0·변경 없음, 그 밖과 `REVIEW` 미확인은 3·변경 없음 | 점검 파일의 0은 적용 가능을 뜻하지 않음. 판정 줄을 읽어야 함 |
| PR base 설명 | "폴더 이동 브랜치 대상 PR은 그 브랜치가 승인 대기라 만들지 않았다" | 인계 요약 "관련 PR"과 통합현황에 정정 표시(원문 보존) | — | PR 생성은 선행 병합과 DEC-05 결정 뒤 |
| `load_id` 인계 | 기존 DB 전환과 신규 설치의 인계값 구분이 한 목록에 섞여 있었음 | 실행 안내 4절을 경우 A·B·C로 다시 씀(전체 ID·해시, `evidence_build_id` 근거) | 검증 로그의 ID와 현재 파일 해시 대조 | 새 코드 기준 인계 ID 공식화는 결정 대기(아래 3) |
| `DB/.venv`와 `preflight` | `pg16_check.sh`는 `DB/.venv`만 썼고, 저장소 안 `DB/.venv`는 누출 검사를 실패시킴 | `ad800ac`: `DB_PY` 지원과 확인 함수 공유. 잘못된 값이면 로그·컨테이너 전에 종료코드 2와 준비 방법 출력. `pg16_check.sh` 9단계에 인자의 원본·근거 폴더 전달 | 잘못된 `DB_PY` 7종 × 두 스크립트 = 종료코드 2·로그 미생성·컨테이너 없음. 공백 든 저장소 밖 Python과 기본 `DB/.venv` 각각 `pg16_check.sh` 9단계 통과. `DB/.venv` 없는 작업 트리에서 `preflight` `PREFLIGHT_OK` | 저장소 안 `DB/.venv`가 있으면 `preflight` 누출 검사가 여전히 실패할 수 있음(검사 범위 유지). 이미 있는 PC는 저장소 밖으로 옮기거나 다른 작업 트리에서 `preflight` |

## 이름 범위: B안(2026-10-26, 사용자 결정)

- 결정한 사람: 사용자(데이터 결정 리드 어채은)의 작업 지시. 이 결정은 데이터 쪽 이름 범위만 정한다. 이 문서의 인프라 확인(아래 표 인프라 칸)을 대신하지 않는다.
- 내용
  - 폴더 `METADATA/`(DEC-04)와 DB 스키마 `metadata`(이 결정)만 바꾼다.
  - 표 `metadata.gen_evidence_daily`, 열 `evidence_build_id`, 생성기·파일 이름, ETL 인자 `--evidence`, 환경변수 `EVIDENCE_RESULTS`, 적재 형식 `watt-pg-v2`, 알림 응답 필드·버전 0.1, 평가·UI 답변 JSON `evidence`는 그대로 둔다.
- 제외한 것
  - 같은 날 로컬에서 만든 명칭 통일안 DEC-20261026-08을 제외했다. 표·열·파일·인자·환경변수·알림 응답 이름 변경, `watt-pg-v3`, 표·열 이름 전환 마이그레이션이 해당한다.
  - 그 작업은 반영 후보에서 빼고 작성자 로컬 보관 브랜치 `archive/data-metadata-naming-dec08`(`675d085`, push 안 함)에 남겼다.
- 유지한 것: 이 결정의 스키마 전환 마이그레이션(`DB/migrations/20261026_schema_evidence_to_metadata/`).
- 반영 후보: `work/data-3b-precreated-load`(로컬. PR #9로 `main`에 반영된 뒤 삭제). DEC-06 3-B 적재 지원을 함께 담았다.
  - 이 코드의 `load_id`는 `002f1165511c773d3041fef1073a3469d8531c7949249c955d5b9ee64c9e31c7`이다. 3-B 커밋에서 `etl.py`가 바뀌었기 때문이다.
  - 이 마이그레이션의 임시 PG16 검사(PASS 52)와 독립 검증(35)을 그 코드에서 다시 통과했다.
  - 근거: [`DB/results/b_plan_3b_20261026/`](../../DB/results/b_plan_3b_20261026/README.md), [`DB/admin/README.md`](../../DB/admin/README.md).

## 의견 및 승인
| 분야/역할 | 검토자 | 의견·OK 여부 | 날짜 |
|---|---|---|---|
| 데이터 | 어채은 | 제안자. 변경 지시(구현 진행) | 2026-10-26 |
| 인프라(DB 스키마·서버 전환) | 양세윤 | OK(구두, 사용자 전달). 이어서 인프라 결정 리드가 문서로 확인함(2026-10-26): 스키마 이름 `metadata`를 통합 서버 기준으로 받는다. 새 서버 DB는 DEC-20261026-06 3-B 절차(`DB/admin/prepare_data_schemas.sql`)로 처음부터 `metadata`라 전환이 필요 없다. 기존 `evidence` DB를 전환할 일이 생기면 이 문서의 전환 절차를 인프라가 실행한다. "결정할 것" 2~5의 답은 기록 없음 | 2026-10-26 |

## 결정 및 적용
- 결정 내용: DB 스키마 이름을 `evidence`에서 `metadata`로 바꾼다(A). 이름 범위는 B안(위 "이름 범위")
- 결정 근거: 데이터 결정 리드 지시, 인프라 결정 리드 구두 확인(사용자 전달, 2026-10-26), 위 "검증"·"후속 보완"·"이름 범위"의 재검증
- Confluence 최종 기록 링크:
- Confluence 업로드 날짜:
- 반영할 코드·문서·Seed: `main` `ba166f8`(PR #9)에 반영됨. 기존 DB 전환 SQL은 `DB/migrations/20261026_schema_evidence_to_metadata/`
- 적용 확인자 / 날짜: 어채은(지시) / 2026-10-26, `main` `3a4d013`에서 확인. 서버 적용 없음(통합 서버 미구축)
