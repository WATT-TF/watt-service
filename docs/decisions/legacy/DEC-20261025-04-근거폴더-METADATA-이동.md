# DEC-20261025-04 — 근거 폴더 `EVIDENCE/`를 `METADATA/`로 이동
- 상태: **적용**(2026-10-26, `main` 반영: PR #9 병합 커밋 `ba166f8a489012279119027f10b2ffb1d2ec887a`). 경과: 데이터 결정 리드(어채은) 지시로 구현·검증(2026-10-25) → 인프라 결정 리드(양세윤) 구두 확인: 사용자가 전달함(2026-10-26). 확인 시각·발언 내용은 기록이 없어 적지 않음 → `main` 반영
- 제안자 / Jira 일감: 어채은(`EOCHAEEUN`) / 미정
- 작성일: 2026-10-25
- 관련 이슈 / 작업 문서: 작업 브랜치 `work/data-evidence-to-metadata`, [`METADATA/이동_대응표.md`](../../METADATA/이동_대응표.md), [DEC-20261025-03](DEC-20261025-03-대용량-근거파일-보관.md)(지정 경로 크기 상한)
- 영향을 받는 분야·작업자: 데이터(근거 생성·적재 입력·DB 검증 테스트), 인프라(`preflight` 크기 검사 대상 경로, DB 검증 스크립트 기본 경로). LLM·UI는 응답·조회 계약이 그대로이고 문서의 파일 위치만 바뀐다(참고)

## 인계 요약

| 항목 | 내용 |
|---|---|
| 담당자 | 어채은(데이터 결정 리드, 이동 지시). 커밋 작성자 `EOCHAEEUN` |
| 작업 브랜치 | `work/data-evidence-to-metadata`(PR #9로 `main`에 포함, 2026-10-26 삭제) |
| 담당 범위 | 근거 폴더 `EVIDENCE/` → `METADATA/` 이동과 실행·import·테스트·설정·문서의 경로 참조. 계산·집계·알림 판정 로직, 원본 데이터, DB 스키마·SQL, 서버 DB는 범위 밖 |
| 작업 기준 커밋 | 통합 기준 `f663ef6`: `main` `fdd7ce0cde76886d42a24804f049cef8712a93b5`에 #5 `f29cc0c` → #7 `fc8ba46` → #6 `916e28e` → #1 `89207b6` → #2 `2db3e06`을 `merge --no-ff`(승인·반영 아님) |
| 검증 대상 코드 커밋 | 이동 `927bf8a`, DEC-03 경로 후보 `5f3305b`. 그 뒤 커밋은 문서만 바꾼다(문서 자신이 든 커밋 SHA는 적지 않음) |
| 현재 변경 내용 | 아래 "범위", [`METADATA/이동_대응표.md`](../../METADATA/이동_대응표.md) |
| 검증 명령·결과·근거 | 아래 "검증". 파일 SHA-256 대조, 공개 조회·비교 함수 134개 결과 대조, CLI, `DB/etl.py` 임시 출력, `python -m unittest discover -s DB`, `scripts/preflight.py`, `scripts/check_docs.py --strict` |
| 미실행 검증과 이유 | 임시 PostgreSQL(DB 접근 코드·SQL 변경 없음), 서버·외부 API(범위 밖), GitHub Actions(트리거 `on: []`), 근거 재생성(`build_evidence.py`는 `--help`만) |
| 의존 사항·결정 대기 | 없음. 인프라 결정 리드 구두 확인(사용자 전달, 2026-10-26)이 DEC-03 대상 경로 후보 `5f3305b`까지 포함한다(아래 표 인프라 칸의 범위). 그 경로는 `scripts/preflight.py` `PATH_SIZE_LIMITS`의 `METADATA/results/gen_evidence_daily.jsonl`로 반영됐다. PR #1~#7은 모두 `main`에 병합됨 |
| 다음 작업 순서 | 없음(완료). 2)~4)는 통합 브랜치 `work/main-integration-20261026`과 PR #9로 진행했다 |
| 관련 PR | PR #9(`work/main-integration-20261026` → `main`, 병합 커밋 `ba166f8`). 이 브랜치만의 PR은 만들지 않았다 |
| 작업 상태 | 완료 |
| 원격 반영 상태 | push됨(`origin/work/data-evidence-to-metadata`, 2026-10-25). PR #9 병합 뒤 브랜치 삭제(2026-10-26) |
| 검증 상태 | 통과(로컬): `preflight` `PREFLIGHT_OK`(pytest 196), 문서 검사 오류 0, DB 테스트 28개 실행·skip 7(DB 연결 없음, 미실행으로 셈). PR #9 통합 브랜치 `9595e0b`: `preflight` 232 통과, 문서 검사 오류 0, DB 테스트 42 통과·skip 7 |
| 통합 상태 | 병합됨(`main`, PR #9 병합 커밋 `ba166f8`) |
| 마지막 확인 시점 | 2026-10-26 14:15 KST, `main` `3a4d013`: `METADATA/` 아래 16개 파일, `EVIDENCE/` 아래 0개 |

## 결정이 필요한 이유

사용자(어채은)가 2026-10-25에 근거 생성 코드·산출물 관리 폴더 `EVIDENCE/`를 `METADATA/`로 옮기고, 실행·import·테스트·문서의 경로 참조를 맞추라고 지시했다. 계산 결과와 원본 데이터는 바꾸지 않는다. 폴더 경로는 여러 영역의 실행 명령·검사·문서가 쓰므로 `CONTRIBUTING.md` 기본 원칙 4에 따라 구현 전에 이 결정로그에 남긴다.

## 범위

**바꾸는 것(폴더 경로)**
- `EVIDENCE/` 아래 파일 16개를 `git mv`로 `METADATA/`로 옮긴다. 산출물·로그 바이트는 그대로다.
- 경로 기본값과 현재 실행 안내:
  - `watt_common/alert_query.py`의 `DEFAULT_RESULTS`
  - `DB/test_dataset.py`·`DB/test_db_contract.py`의 `EVIDENCE_RESULTS` 기본값
  - `DB/scripts/pg16_check.sh`의 두 번째 인자 기본값
  - `.gitattributes`·`.gitignore`의 폴더 패턴, `.env.example` 설명
  - 테스트 안내 문구, 개발 안내·`CONTRIBUTING.md`의 현재 경로

**유지하는 것(이름·계약·기록)**
- 평가 응답 JSON의 `evidence` 필드, 제공사 스키마, `source_file` 값
- DB 스키마 `evidence`와 테이블·열 이름. SQL 변경과 서버 DB 작업은 하지 않는다
- `evidence_build_id`, `load_id` 계산 방식, `mapping.json`의 `area: "evidence"`, `etl.py --evidence` 인자 이름
- 산출물 이름(`gen_evidence_daily.jsonl` 등)과 생성 스크립트 이름 `build_evidence.py`
- 환경변수 이름 `EVIDENCE_RESULTS`(경로를 지정하는 이름. 바꾸면 각자 설정이 깨지므로 유지)
- 과거 기록: `DB/HANDOVER.md`, `DB/README.md`(evidence 버전 인계 기록), `METADATA/results/verification_log.md`·`test_run.log`, 날짜가 붙은 과거 문서, 통합현황의 과거 실행 기록
- `DB/etl.py`의 주석 한 줄(`EVIDENCE/results/build_info.json`): `etl.py` 바이트가 `load_id` 계산 입력이라 동작과 무관한 주석은 고치지 않는다

이전 경로와 새 경로의 대응은 [`METADATA/이동_대응표.md`](../../METADATA/이동_대응표.md)에 둔다.

## DEC-03과의 관계 (결정 필요)

- DEC-03 채택 정책은 "정확한 상대 경로 `EVIDENCE/results/gen_evidence_daily.jsonl` 한 건만 30 MiB"다.
- 이동 뒤 같은 파일(바이트 동일)의 경로는 `METADATA/results/gen_evidence_daily.jsonl`이다. 키를 그대로 두면 `preflight` 크기 검사가 10 MiB로 실패한다.
- DEC-03은 "상한이나 대상 경로를 바꾸면 정책 변경으로 기록·검토하고 영향 분야 결정 리드 전원 `OK`"를 요구한다.
- 이 작업 브랜치는 키를 새 경로로 바꾼 **후보 커밋을 따로** 둔다. 상한 30 MiB, 한 건, 정확한 경로 방식은 그대로다. 이 후보를 반영하려면 DEC-03 규칙에 따른 확인이 필요하다.

## 선택지와 영향

| 선택지 | 내용 | 영향 |
|---|---|---|
| A. 폴더 전체 이동 + DEC-03 키 갱신(이 작업) | 산출물을 한 폴더에서만 관리 | DEC-03 대상 경로 변경 확인 필요 |
| B. 큰 파일만 `EVIDENCE/`에 남김 | DEC-03 키 유지 | 산출물이 두 폴더로 나뉨. 사용자 지시("두 폴더에 중복 관리하지 않음")와 맞지 않아 택하지 않음 |
| C. 옛 경로 호환 링크·폴더 유지 | 옛 명령도 동작 | 산출물 위치가 둘로 보임. 현재 팀 호출 지점(아래 대응표)은 모두 새 경로로 바꾸므로 두지 않음 |

## 검증 [2026-10-25, 로컬]

작업 브랜치 `work/data-evidence-to-metadata`. 기준은 `main` `fdd7ce0`에 승인 대기 PR을 검증된 순서로 합친 통합 기준 `f663ef6`(#5 `f29cc0c`, #7 `fc8ba46`, #6 `916e28e`, #1 `89207b6`, #2 `2db3e06`). 이 기준 포함은 그 PR들의 반영·승인이 아니다.

| 확인 | 결과 |
|---|---|
| 파일 바이트 | 16개 모두 이동 전후 SHA-256 같음(이동 커밋 `927bf8a` 기준). 폴더 안 안내 문서 2개는 이후 경로 문구만 수정 |
| 공개 조회·비교 함수 | 기본 경로로 호출한 결과 134개(알림 39건)가 이동 전후 같음 |
| CLI | `alert_query`·`alert_compare` 결과가 함수 결과·저장된 샘플과 같음 |
| ETL(임시 출력) | `load_id` `e222da14…`·`evidence_build_id` `20261021T063836Z-3672598b` 그대로, `validation.json`·`schema.sql` 같음 |
| DB 테스트 | 28개 실행, skip 7(DB 연결 없음), 이동 전과 같음 |
| `preflight` | `PREFLIGHT_OK`(내부 pytest 196 통과·skip 0, 공개 질문 20건 17/2/1, 누출 감사 통과, 지정 경로 상한이 `METADATA/results/gen_evidence_daily.jsonl`에 적용됨. 22:39 KST, 작성자 PC 원본 경로를 가리고 원본 패키지 명시). 통합 기준(194)보다 2개 많다: 기본 근거 경로 확인 1개, 이동 전 경로가 이제 10 MiB인 사례 1개. DEC-03 키를 바꾸지 않은 `927bf8a` 상태에서는 크기 검사가 `METADATA/results/gen_evidence_daily.jsonl (19262637 bytes > 10 MiB limit)`로 실패한다 |

상세와 잔존 경로 분류는 통합현황 3절 "근거 폴더 이동"과 이동 대응표에 있다.

## 의견 및 승인
| 분야/역할 | 검토자 | 의견·OK 여부 | 날짜 |
|---|---|---|---|
| 데이터 | 어채은 | 제안자. 이동 지시(구현 진행) | 2026-10-25 |
| 인프라(검사·DB 스크립트, DEC-03 대상 경로) | 양세윤 | OK(구두, 사용자 전달). 이어서 인프라 결정 리드가 문서로 확인함(2026-10-26): PR #9로 반영된 `METADATA/` 경로(`.dockerignore`·`.gitattributes`·`.env.example` 주석, DEC-03 대상 경로 `METADATA/results/gen_evidence_daily.jsonl`). [로컬 확인, WSL] preflight 크기 단계가 이 경로에 30 MiB 상한을 적용 | 2026-10-26 |

## 결정 및 적용
- 결정 내용: 근거 폴더 `EVIDENCE/`를 `METADATA/`로 옮긴다(위 "범위"). 이름 범위는 B안([DEC-20261026-05](DEC-20261026-05-DB스키마-metadata-이름변경.md) "이름 범위")
- 결정 근거: 데이터 결정 리드 지시, 인프라 결정 리드 구두 확인(사용자 전달, 2026-10-26), 위 "검증"
- Confluence 최종 기록 링크:
- Confluence 업로드 날짜:
- 반영할 코드·문서·Seed: `main` `ba166f8`(PR #9)에 반영됨
- 적용 확인자 / 날짜: 어채은(지시) / 2026-10-26, `main` `3a4d013`에서 파일 위치 확인
