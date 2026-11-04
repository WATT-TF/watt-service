# 운영보고서(주간·월간) BE 전달 자료

- 작성: 2026-11-01 밤, 어채은(data·FE). Claude 초안.
- 받는 사람: 양세윤(BE·infra), 이주영(공유·합의). P3-B02 범위.
- 기준: `watt-service` main `83d8758`.
- 설계 근거: 「운영보고서 자동 생성 제안 v2」 + 「v2.1 보완」(어채은, 11/01). 실제 계산값이 들어 있어 저장소 밖에서 공유한다. 이 문서에는 be에 필요한 결정만 옮겼다.
- **이 폴더가 BE 전달의 단일 출처다.** 질문·회신은 PR #89 코멘트로 남긴다. 화면 구현은 FE PR #91.
- 실제 값이 들어간 화면 시안은 공개 문항과 겹치므로 이 폴더와 저장소에 넣지 않는다. 이 폴더의 숫자는 모두 **가짜 값**이다.

---

## 0. 요약

1. 보고서는 **주간 팀내·월간 운영진 2종**이다. 본문은 data가 JSON(계약 v1.0)으로 만들고, be가 검증·저장한 뒤 그 JSON 하나로 HTML·PDF를 그린다. 화면과 템플릿은 숫자를 계산하지 않는다.
2. **외부 데이터는 쓰지 않는다**(어채은 결정 11/01). 일별 실적 API 대조 알림(`SOURCE_MISMATCH`)과 알림 상세의 API 필드는 화면·보고서에서 뺀다(6절).
3. be가 할 일:
   - **API 4개 + 명령 1개**(2절)
   - **DB 변경 SQL 1개**(3절): 임시 PG16에서 시험 통과
   - **WeasyPrint로 HTML→PDF**(5절): 시안을 실제 WeasyPrint 70.0으로 그려 확인함
4. 일정은 v2와 같다. HTML·저장은 11/03, 서버 PDF는 11/04다(8절).
5. **홈 화면(보고서 다음 순서):** 홈 요약 API 1개를 요청한다. 설비 목록은 API에서 받고 표시명은 FE 정의를 쓴다(9절, 11/01 회신).
6. **앱 자료 출처는 리플레이로 통일한다**(11/01, 양세윤 동의). "일반 모드"는 리플레이를 2026-09-01까지 진행한 상태로 대신하고, `WATT_REPLAY_MODE=off`는 비상 경로로 남긴다. 의견 요청·회신·답장은 `01_리플레이통일_의견요청_회신_답장.md`.

## 1. 폴더 구성

| # | 자료 | 파일 | 상태 |
|---|---|---|---|
| 1 | 설계 문서 | v2 + v2.1 보완(저장소 밖 공유) | 초안. 결정 1~3은 이주영 합의 대기 |
| 2 | 본문 JSON 계약 + 가짜 값 예시 | `contract/report_body.schema.json`, `contract/examples/*.json`(4종), `contract/validate_examples.py`, `contract/make_fake_examples.py` | 검증 통과(`contract/validate.log`) |
| 3 | API 요청서 | 이 문서 2절 | — |
| 4 | DB 변경 요청 | `db/report_db_change.sql`, `db/app_privilege_check.patch`, `db/run_pg16_check.sh`, `db/pg16_check.log` | 임시 PG16 시험 통과 |
| 5 | 보고서 디자인 | `design/report_tokens.css`, `design/report_a4_sample.html`·`.pdf`, `design/render_sample.py` | WeasyPrint 70.0 렌더링 확인(14쪽) |
| 6 | 알림 화면 회신 | 이 문서 6절 | 외부 데이터 제외 포함 |
| 7 | #78 요청 항목 정리 | 이 문서 7절 | B-11·B-12·B-15 결정 필요 |
| 8 | 홈 요약 API 요청·설비 목록 | 이 문서 9절, 화면 FE PR #91 | 설비 목록 회신 받음(11/01) |
| 9 | 리플레이 통일 의견 요청·회신·답장 | `01_리플레이통일_의견요청_회신_답장.md` | 동의 받음. backfill 범위·비상 경로 보완은 답장 대기 |

## 2. API 요청서

### 2-1. 엔드포인트

| API | 지금(main 83d8758) | 요청 |
|---|---|---|
| `POST /api/documents/reports` | 없음 | 수동 생성. 요청 `{report_kind: "weekly"\|"monthly", period_start: "YYYY-MM-DD", facility_ids?: [...], sections: ["daily","facility"]의 부분집합}` → `201 {document_id, attempt_id}`. 같은 기간을 다시 만들면 새 문서(수동은 중복 제약 없음) |
| `GET /api/documents` | `category`가 `question\|efos\|alarm\|smp`만 받음(`routes_documents.py:154`) | `category`에 `report` 추가, `report_kind`(weekly·monthly) 필터 추가 |
| `GET /api/documents/{id}` | 있음 | `body`에 본문 JSON(계약 v1.0)을 그대로 담는다. `answer_scope`는 보고서면 `body.facilities.ids`·`body.period`로 채운다 |
| `GET /api/documents/{id}/export?format=html\|pdf\|hwpx` | 없음 | HTML 11/03, PDF 11/04, 한글(HWPX) 11/03 월간 · 11/04 주간(P3-F07). 저장된 `body` + 템플릿 버전으로 그린다. 파일명 예: `운영보고서_주간_2025-04-14.pdf`, `운영보고서_월간_2025-04-01.hwpx` |
| `GET /api/documents/{id}/events` | 없음 | 그 문서의 실행 기록(시작·검증 완료·저장 완료·출력 완료·실패). 화면 "계산·검증 근거" 탭용. 실패 목록 화면은 후속 |
| `report-backfill`(be 명령) | 없음 | 자동 보고서. 화면 버튼 없음. **범위(11/01 양세윤 권장):** 이 세대 reset 시점의 공개 상한 기준 직전 완결 4주·직전 완결 1개월 + 그 뒤 새로 완결된 주·월 전부. 그 전 기간은 수동 생성(D4)으로 만든다 |

### 2-2. 생성 규칙

- **기간:** 주간은 월요일 시작 7일, 월간은 1일 시작 달력 월. 끝나지 않은 기간, 데이터 기간(2023-11-01~2026-08-31) 밖, 공개 상한 밖이면 **422**.
- **설비:** `facility_ids`를 생략하면 "보고서 종료일까지 첫 기록이 확인된 설비"다(v2 2-6). 일부 설비 선택은 v2.1 9-8 결정 전까지 받는다. 고른 설비는 고유 키에 들어간다.
- **절:** 끌 수 있는 것은 일별실적(주간)·설비별실적뿐이다. 월간에는 일별실적 절이 없어 `daily`를 보내도 빼고 만든다(오류 아님). 요약 3문장, 머리(기간·자료 기준), 확인사항, 계산근거, 한계, 출처는 늘 들어간다(화면에서 "필수" 잠금, 계약 `sections.always`).
- **본문 생성:** be는 data 함수를 부른다(질문 경로를 거치지 않음). data(어채은)가 `watt_data.report`로 제공한다(주간 P3-D03, 월간 P3-D04).
  ```python
  from watt_data.report import AlertDay, AlertSnapshot, ReportCheckFailed, ReportRequestError, build_report_body

  build_report_body(kind, period_start, facility_ids=None, sections=("daily", "facility"),
                    mode="normal", as_of=None, *, alerts: AlertSnapshot,
                    generated_at=None) -> dict   # 계약 v1.0 본문. 검증 실패면 ReportCheckFailed(stage, error_code, detail)
  ```
  - **처음 제안과 달라진 점(11/02):** `alerts`(키워드 인자)를 더했다. 알림은 DB에 있으므로 be가 한 요청 안에서 읽어 넘긴다
    (`AlertSnapshot(source, load_id, replay_generation, rule_version, days=(AlertDay(alert_id, type, facility_id, day), …))`,
    리플레이는 `replay.v_alert_days`). `build_report_body`는 DB에 붙지 않는다.
  - **리플레이 알림 읽기(P3-D05):** `repository.get_replay_report_alerts(conn)` → `ReplayReportAlerts(as_of_date, public_until, snapshot)`.
    `v_clock`·`v_alert_days`·`v_alerts`를 SQL 문 하나로 읽어 세대·공개 상한이 섞이지 않는다(watt_app으로 읽을 수 있음).
    리플레이 초기화 전이면 `ReplayNotInitializedError`(503). 사용 예:
    ```python
    got = repository.get_replay_report_alerts(conn)
    body = build_report_body("weekly", period_start, mode="replay", as_of=got.as_of_date, alerts=got.snapshot)
    ```
  - **비상 경로(off):** be가 `monitoring.alert_dates` + `monitoring.alerts.유형코드`로 `AlertDay`를 만들고 `SOURCE_MISMATCH`를 뺀다.
    `AlertSnapshot("monitoring", load_id, None, ALERT_RULE_VERSION, days)`. 효율 저하일이 들어간 #63 이후 적재본에서만 쓴다
    (그 전 적재본이면 효율 저하일이 "적용 · 0건"으로 잘못 나온다). 판별은
    `repository.monitoring_load_supports_report(require_load(...)[1])`가 거짓이면 503으로 돌려준다.
  - 확인사항 `checks.low_efficiency`(11/02): 기간에 판정한 설비-일이 있거나 효율 저하일 알림이 있으면 `applied`
    (`facility_days` = 알림 날짜 수, 0일 수 있음), 없으면 `not_applied` + 사유(기상 자료 없음·맑은 날 없음·직전 60일 비교일 부족 등)를
    `label`에 적는다. 화면은 `label`을 그대로 보인다(0건과 미적용 구분, v2 2-5).
  - `rule_version`은 `watt_data.report.ALERT_RULE_VERSION`(`alert-rule-1.0`)을 쓴다. 적재 `build_id`는 쓰지 않는다.
  - `mode="replay"`면 `as_of`(가상 기준일)가 필요하고 공개 상한은 `as_of - 1`이다. `public_until`을 넘기지 않는다. 알림 출처도 `replay`여야 한다.
  - 검증 3단계(입력 검사·04 행별 대조·집계 연결)는 함수 안에서 돈다. 통과하면 `verification`에 결과가 들어 있고,
    걸리면 본문 없이 `ReportCheckFailed`가 난다. `duplicate_key`는 `not_run`으로 두니 be가 저장할 때 채운다.
- **검증 → 저장:** be는 계약 스키마로 다시 검증하고 아래 순서로 저장한다(v2.1 2-2).
  1. 시작 이벤트(`started`)를 따로 커밋한다.
  2. data 검증 3단계를 거친다:
     - 입력 검사(중복·SMP 값·결합키·행 수)
     - 04 행별 대조(짝수 반올림 정확 일치)
     - 집계 연결 검사(차이 0.01원 미만)
  3. **문서 INSERT와 `saved` 이벤트를 한 연결·한 트랜잭션**에 넣는다. 지금 `documents.py`는 메서드마다 연결을 열어서, 연결을 받는 저장 함수가 새로 필요하다.
     ```text
     save_report_with_event(conn, document, event)
     ```
  4. 실패하면 롤백하고, `failed` 이벤트(stage·error_code·detail)를 따로 커밋한다.
  5. DB 자체가 실패하면 구조화된 서버 로그에 남긴다.
- **자동 보고서 중복:** `INSERT … ON CONFLICT DO NOTHING RETURNING id`를 쓴다.
  - 0행이면 `source.report_key`로 기존 id를 조회하고 `skipped_duplicate` 이벤트를 남긴다.
  - 고유 키 계산은 `contract/validate_examples.py`의 `report_key()`를 그대로 쓴다(정렬 JSON의 sha256).
  - 키 항목: 종류, 시작일, 설비 ID, 절, 제공 파일 해시, 리플레이 세대(비상 경로 off면 알림 `load_id`), 계산·알림 규칙·본문 스키마 버전.
  - 문서 `source`에는 `{type: "report", report_key, ...}`를 넣는다.

### 2-3. 오류 규칙

| 상황 | 응답 | 실행 기록 |
|---|---|---|
| 기간 잘못됨·끝나지 않음·범위 밖 | 422 `period_invalid` / `period_incomplete` / `out_of_range` | 기록하지 않음(요청 검증) |
| 종료일까지 기록 없는 설비·끌 수 없는 절 | 422 `facility_invalid` / `section_invalid` (11/02 추가) | 기록하지 않음(요청 검증, `ReportRequestError.code`) |
| data 검증 실패 | 422 `report_check_failed` + `{stage, error_code}` | `failed`(stage = input_check · row_check_04 · aggregate_check) |
| 저장 실패 | 503 `storage_unavailable` | `failed`(stage = save) |
| HTML·PDF 출력 실패 | 500 `export_failed` | `failed`(stage = export_html · export_pdf). 저장된 본문은 그대로 둔다 |
| 문서 없음·삭제됨 | 404 `not_found` | — |

- **FE는 PDF 실패를 브라우저 인쇄로 숨기지 않는다**(#78 `downloadPdf`는 401·500에도 인쇄로 넘어간다 → 고친다). 브라우저 인쇄는 별도 버튼이다.
- 불일치는 "데이터 오류"가 아니라 "**제공 파일 간 값 차이**"로 적는다(11 가이드라인 3절).
- 실행 기록은 `app.report_events`에만 쓴다. 질문 이력(`app.qa_history`)과 채점 때 수집하는 `logs/*.jsonl`에는 쓰지 않는다.

## 3. DB 변경 요청

파일: `db/report_db_change.sql`. app 스키마는 be·infra가 바꾸므로, `infra/db/app_schema.sql`의 `app.documents` 정의 뒤, 권한 블록 앞에 넣어 주세요.

| 변경 | 내용 |
|---|---|
| 분류 | `documents_category_check`에 `report` 추가. DROP·ADD를 ALTER 한 문장으로 해서 ADD가 실패하면 DROP도 되돌려진다 |
| 자동 보고서 중복 방지 | `source->>'report_key'`(sha256 64자) 부분 유일 인덱스 `WHERE is_auto AND format='report'` + 자동 보고서는 키 필수 CHECK(`NOT VALID`라 키 없는 옛 행은 그대로 둠) |
| 실행 기록 표 | `app.report_events`(attempt_id·event·trigger·report_kind·period_start·report_key·document_id·user_id·stage·error_code·message·detail·occurred_at). 이벤트 6종: started·validated·saved·skipped_duplicate·exported·failed. `failed`는 stage·error_code 필수 |
| 권한 | `watt_app` SELECT·INSERT, `watt_readonly` SELECT. 고치거나 지울 수 없다 |
| 권한 점검 | `db/app_privilege_check.patch`. 패치하지 않으면 기존 점검이 `report_events INSERT 가능`으로 실패한다(시험에서 확인) |
| smoke | `infra/scripts/db_smoke.sh`에 `UPDATE/DELETE app.report_events`가 거부되는지 확인하는 줄 추가 요청 |

**임시 PG16 시험** (`db/run_pg16_check.sh`, 결과 `db/pg16_check.log`, PostgreSQL 16.15)

```bash
# 저장소 루트에서. 패치한 점검 파일을 임시로 만든 뒤 시험(포트 55439 임시 컨테이너, 끝나면 삭제)
D=docs/guides/운영보고서_BE전달/db
patch infra/db/app_privilege_check.sql -o /tmp/app_privilege_check.patched.sql < $D/app_privilege_check.patch
bash $D/run_pg16_check.sh infra/db/app_schema.sql infra/db/app_privilege_check.sql /tmp/app_privilege_check.patched.sql
```

- main의 `app_schema.sql`을 먼저 적용하고, 그 위에 키 없는 옛 자동 보고서가 있는 상태에서 시험했다.

| 시험 | 결과 |
|---|---|
| 반복 실행 3회(데이터 있는 상태 포함) | 통과 |
| 패치한 권한 점검 | `APP_PRIVILEGE_CHECK_OK` |
| 수동 보고서 추가, 자동 보고서 같은 키 두 번 → 두 번째 0행 → 키로 기존 id 조회 | 통과 |
| 키 없는 자동 보고서, 없는 분류 | 거부 |
| 문서 + `saved` 이벤트 한 트랜잭션 / 이벤트가 실패하면 문서도 되돌려짐 | 통과 |
| `failed`에 stage 없음 | 거부 |
| `watt_app`의 UPDATE·DELETE, `watt_readonly`의 INSERT | 거부 |
| 동시 생성: A가 같은 키를 잡은 동안 B가 기다렸다가 0행 | 통과(문서 1건) |

- 기존 `postgres` 컨테이너(:5432)는 건드리지 않았다(포트 55439 임시 컨테이너, 끝난 뒤 삭제).
- 공용 `watt_poc`에 적용하는 것은 시험하지 않았다.

## 4. 본문 JSON 계약 v1.0

`contract/report_body.schema.json`(JSON Schema 2020-12).

- **숫자 = `{value, unit, display, display_unit}`.**
  - `value`: 반올림 전 값
  - `display`: 표시 문자열
  - 템플릿·FE는 `display`만 찍는다(README 68행 취지).
  - 표시 자릿수: MWh 3자리, % 2자리, 원 0자리(주간), **만 원 소수 1자리(월간)**, 원/kWh 2자리, 비 4자리, kW 0자리(소수 용량은 2자리).
  - 값이 없으면 `value: null` + `display`("—"·"관측 전"·"결측"·"미제공"·"비교 불가") + `reason`.
- **비교:** `comparisons[]`가 기간·일수·가능 여부·사유·공통 설비를 가진다. KPI 비교는 `current`(비교에 쓴 이번 값)와 `facility_basis`(all·common)를 함께 둔다. 2026-04 이후 전년 비교는 공통 설비 기준이다(예시 4번).
- **알림:** `checks.alerts.items[].type`에 `SOURCE_MISMATCH`가 들어오면 스키마가 거부한다. `basis.alerts.external_data`는 `false` 고정이다.
- **기록 현황(11/02 보완):** `checks.records` = `{recorded, expected}`(설비·일). 화면 ②·⑥의 "기록 설비·일 41 / 42"용이며, data가 계산하고 화면은 표시만 한다.

  | 값 | 기준 |
  |---|---|
  | 기록 설비·일 `recorded` | 중복을 제거한 유효 설비×날짜 행 수(발전량 0 행 포함) |
  | 기대 설비·일 `expected` | 대상 설비마다 기간 안에서 첫 기록일 이후 날짜 수의 합 |
  | 누락 설비·일 | 기대 중 행이 없는 수 = `expected − recorded` = `missing_rows.facility_days`(보간하지 않음) |
  | 0 기록 설비·일 | 행은 있고 발전량이 0인 수 = `zero_records.facility_days`(`recorded`에 포함) |

  - 신규 설비의 첫 기록 전 날짜는 기대에 넣지 않는다(예: BR-PV06·07은 2026-04-01부터).
  - 기간 중 용량 변경은 셈에 영향이 없다(용량은 `capacity`·`capacity_record_date`가 따로 맡는다).
  - 대상 설비인데 기간 내내 행이 없으면 그 날짜는 모두 누락이다.
  - `facility_table`의 `days_recorded`·`days_expected` 합과 같다. 검증기는 설비별 합, `expected − recorded = 행 누락`, `0 기록 ≤ 기록`을 확인한다.
- **첫 달 월간:** 전월 자료가 없으면 `settlement_change.ratios` 세 값은 모두 `value: null`(비교 불가 + 사유)이고 `relation_text`에 사유를 쓴다. 검증기는 전월 비교 가능 여부와 비율이 비었는지가 서로 맞는지 확인한다.
- **한계:** caveat는 적용 조건을 판정해 해당하는 것만 넣는다(README 42행). 기상을 쓰지 않는 월간에는 `NO_WEATHER_2026`을 넣지 않는다.
- **고정 문구:** 출처 문구(11 가이드라인 권장 문구)와 확인사항 안내("합산하지 않습니다")는 `const`로 고정했다.

**예시 4종** (`contract/examples/`, 모두 가짜 값)

| 파일 | 보여 주는 것 |
|---|---|
| `weekly_fake.json` | 주간 기본. 행 누락 1건, 정보 알림 6건 |
| `monthly_fake.json` | 월간 기본. 본부별, 13개월 추이, 추정 정산액 변화 |
| `insufficient_weekly_fake.json` | 자료 부족. 첫 완결 주(2023-11-06~12), 전주 일부가 데이터 기간 밖이라 "비교 불가", 일사 "관측 전" |
| `monthly_2026_composition_fake.json` | 설비 구성 변경. 8기, 전월·전년 비교는 공통 6기, 용량 변경 정보 5건, `SHORT_HISTORY_FACILITY` |

**검증** (`contract/validate_examples.py`, be·data 테스트에 옮겨 쓰는 참고 구현)

- 스키마
- 11 가이드라인 금지 표현
- "추정" 없는 정산액·정산단가
- 요약 3문장(원인·평가 표현 금지)
- 평균 종류 표기
- 집계 연결: 일별·설비·본부 합계 = KPI, 13개월 마지막 달 = 당월, 추정 정산액 비 = 발전량 비 × 추정 정산단가 비
- 고유 키 재계산
- 음성 시험 2종: 외부 데이터 알림 거부, 원인 표현·"추정" 누락 검출

```bash
# 저장소 루트에서(jsonschema 는 개발 환경에 있음)
D=docs/guides/운영보고서_BE전달/contract
uv run python $D/validate_examples.py $D/report_body.schema.json $D/examples/*.json
uv run python $D/make_fake_examples.py $D/examples   # 예시 다시 만들기(가짜 값)
```

**저장소 규칙:**
- 테스트는 **합성 입력** 또는 실행 시 독립 계산으로 기대값을 만든다. 실제 값을 예시 JSON·테스트 기대값에 고정하지 않는다(팀 규칙 5번. 월별·일별 추정 정산액은 공개 문항과 같은 지표다).
- 이 폴더의 예시는 가짜 값이므로 저장소에 넣어도 된다.

## 5. 디자인 자료

| 파일 | 내용 |
|---|---|
| `design/report_tokens.css` | 색·글꼴 토큰(be `templates/report/tokens.css` 와 같은 파일, 테스트로 대조). v0.2(11/04)부터 한글 보고서와 같은 남색 `#1B3A5C`·표 머리 `#E9EEF4`·증가 `#C8423A`/감소 `#2F62B8` 을 더했다. 글자색은 모두 4.5:1 이상 |
| `design/report_a4_sample.html` | A4 인쇄 시안 v0.1(11/01). 예시 4종을 그린 14쪽. 지금 PDF 모양은 아래 v0.2 |
| `design/report_a4_sample.pdf` | 위 HTML을 **WeasyPrint 70.0**으로 그린 결과(일회용 컨테이너 `python:3.12-slim`) |
| `design/render_sample.py` | JSON → HTML 참고 구현(표준 라이브러리). be는 Jinja2 등으로 옮기면 된다 |

**문서 틀(v0.2, 11/04)** — 한글(HWPX) 월간 보고서와 같은 모양으로 맞췄다(11/04 어채은 요청 "PDF 양식을 한글만큼").
- 첫 쪽 머리: 문서 이름 · 결재란(담당·검토·승인, 서명 칸 비움) → 제목 상자(남색 굵은 윗선, 월간 = "2025년 4월 태양광 운영실적 보고",
  주간 = 본문 제목의 이름 / 기간 두 줄) → 작성일 · 작성자(문서 작성자, 한글 보고서와 같은 줄).
- 제목은 □, 항목은 ○, 표·그림 제목은 `< … >` 가운데, 주석은 ※. 표는 위아래 남색 굵은 선 · 머리 줄 바탕 · 안쪽 가는 선.
- 둘째 쪽부터 쪽 머리(왼쪽 제목 · 오른쪽 "보령·신보령 태양광 운영보고서"), 쪽 번호는 아래 가운데 `- 1 / 4 -`.

**쪽 구성** — 요약 문장·알림 수에 따라 길이가 달라 쪽을 고정하지 않고 이어 쓴다. 표·그림은 쪽 사이에서 끊지 않는다(긴 알림 표만 머리 줄을 되풀이하며 나뉜다).
- 주간 보통 3쪽: □ 개요 · □ 주요 실적(요약 3문장 · 핵심 지표 6칸 · 일별 그래프 · 낮은 일자 · SMP) → □ 일별 실적 → □ 설비별 실적 →
  □ 확인사항 → □ 한계·유의사항(두 단) → □ 근거·출처 → □ 회의 후 확인 사항.
- 월간 보통 본문 2쪽 + 부록 2쪽(부록은 새 쪽에서 시작):
  - 본문: □ 개요 · □ 주요 실적(요약 · 핵심 지표 · 13개월 발전량 막대 · 13개월 추정 정산액 선) → □ 전월·전년 비교(주요 지표 비교 표 =
    KPI 비교 전부, 주요 지표 증감률 그림 = 한글 보고서와 같은 막대) → □ 본부별 실적 → □ 추정 정산액 변화(표 · ○ 정산액 관계).
  - 부록: A 확인사항 · B 설비별 · C 13개월 표 → □ 한계·유의사항 → □ 근거·출처 → □ 경영진 확인·결정 요청.
- 11/04 Pretendard GOV로 실제 제공 데이터 전 기간을 그려 월간 36건(예시 2건 포함) 모두 4쪽, 주간 50건 3쪽을 확인했다
  (예외: `insufficient_weekly_fake` 4쪽 = 제목 꼬리표 줄 때문). 쪽 수 테스트는 Pretendard GOV가 있을 때만 쪽 수를 본다
  (나눔고딕으로 대체되면 글자 폭이 달라 8기 달이 5쪽이 될 수 있다).

**인쇄 규칙**
- A4, 여백 17·14·16mm. 글자 9pt(12px) 이상. 숫자 열은 오른쪽 정렬, `tabular-nums`.
- 상태는 색 + 아이콘 + 단어. 정상 상태(미적용·해당 없음·미실행)는 회색이다.
- 증감은 ▲▼ + 부호 + 색(증가 빨강 `#C8423A` · 감소 파랑 `#2F62B8`). 화면(fe `Trend.jsx`, 11/03 결정)·한글 보고서와 같다.
- 그래프 라벨은 이번 기간만 단다. 13개월 그래프는 당월·전년 동월만 진하게 칠하고 값을 달며, 13개 값은 부록 C 표에 둔다.
- 비교할 수 없는 기간은 표 칸에 "비교 불가", 사유는 표 아래 ※ 로 한 번 적는다. 비교할 막대가 하나도 없으면(첫 달) 증감률 그림을 뺀다.
- 결재란·검토란은 인쇄용 빈칸이고 앱에 저장하지 않는다.
- 템플릿 판 표기(`report-tpl-0.1`)는 본문 `basis.versions.template`(data `envelope.py`)과 같은 값이라 이번에 올리지 않았다(올리면 data 와 함께).

**be 이미지(서버 PDF)**
- `libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-nanum` + `pip install weasyprint`. 시안 PDF에는 NanumGothic·NanumGothic-Bold가 내장됐다.
- 기호 ▲▼−≈×Σ는 나눔고딕에 없어 DejaVu Sans로 대체됐다. 시험 이미지에서는 `fonts-dejavu-core`가 `fonts-nanum`과 함께 설치됐다.
- Pretendard(OFL)는 apt에 없어 글꼴 파일을 이미지에 넣는다. 지금 `be/Dockerfile`은 화면(fe `pretendard-gov`)과 같은 Pretendard GOV 1.3.9 TTF 4종(Regular·Medium·SemiBold·Bold, 배포본 `alternative/`)을 공식 저장소 태그에서 체크섬으로 고정해 받는다. OTF(CFF)를 넣으면 MuPDF 계열 뷰어에서 글자가 빠져 TTF를 쓴다. Pretendard GOV에는 ▲▼−≈×Σ가 있어 DejaVu 대체 없이 그려진다. 나눔고딕·DejaVu는 대체 글꼴로 남긴다.
- **`be/Dockerfile`(compose `app` 프로필)에만** 넣는다. 채점 때 `docker compose`로 도는 기본 서비스는 `agent`뿐이다. `uv.lock`은 공용이므로 11/03 태그 전에 넣으면 채점 드라이런을 다시 돌린다.
- HWPX는 1차에서 뺐다가 11/03 어채은 결정으로 월간을 넣고, 11/04 주간도 같은 수준으로 넣었다(P3-F07, `be/src/watt_be/report_hwpx.py`).
  처음(0.1)은 받은 `공문형_월간보고_양식.hwpx` 빈칸 채우기였으나, 11/03 검토에서 `[ ]` 빈칸·선 없는 표·옛 글꼴 때문에
  "쓸 수 없다"는 의견을 받아 0.2부터 개조식 월간 보고서(A4 2쪽)를 코드로 만든다(`report_hwpx_doc.py`).
  - 차례: 결재란(담당·검토·승인, 서명 칸 비움) → 제목 상자 → 작성일·작성자 → □ 개요 → □ 주요 실적(요약 문장·주요 지표 비교 표·
    증감률 그림) → □ 설비별 실적 → □ 확인사항(알림 표·정산액 관계) → ※ 참고. 쪽 번호 아래 가운데.
  - 글꼴: 제목·□ HY헤드라인M, 나머지 맑은 고딕(한글·윈도우 기본). 표 칸 너비는 맑은 고딕 10pt 실측 + 여유 2 mm.
  - 값: 본문 `kpis[].compare`의 총량 비교만(전월·전년 동월·전년 동일 누계). 정산액·SMP는 본문에 전월 비교만 있어 전월 기준이다.
    공통 설비 비교는 비교 기준에 "(공통)"을 붙이고, 비교 불가는 "비교 불가" + 사유를 ※ 참고에 적는다. be는 계산하지 않는다.
  - 원인 칸 없음(확인사항 = 알림 목록·정산액 산술 관계 문장). 자료 없는 공문 칸(수신자·문서번호 등)은 만들지 않는다.
  - 그림: Pillow(weasyprint 의존성, `uv.lock` 그대로) 300 dpi. 원래 크기 = 표시 크기라 한글에서 잘리거나 늘어나지 않는다.
    비교할 막대가 없으면(첫 달) 그림을 넣지 않는다.
  - 미리보기는 근사(HTML)이며 실제 한글로 연 확인은 아직 없다.

## 6. 알림 화면 회신 (v2 부록 A + 외부 데이터 제외)

> **[알림 기능 정리] 정정·보완**
> - 알림 유형은 현재 적재에 있는 값인지 검사합니다. 등급은 `확인 요청`·`정보` 두 값만 받습니다(적재와 무관).
> - 유형 필터 목록은 **필터 없이 부른** A1 `by_type` 키로 만들어 주세요. 필터를 건 A1은 유형이 줄어듭니다.
> - 리플레이 알림은 be 연결 뒤 쓸 수 있습니다. 지금 be 알림 API는 늘 일반 모드입니다.
> - 브라우저 읽음 상태 키: 일반 모드 `load_id + alert_id`, 리플레이 `generation + alert_id`.
> - 적재 또는 리플레이 세대가 바뀌면 유형 목록을 다시 읽고, 더 이상 유효하지 않은 선택 필터와 브라우저 읽음 상태를 갱신합니다.
> - 효율 저하일(`LOW_EFFICIENCY`) 등급은 `확인 요청`입니다. #63 병합·재적재 전에는 나오지 않습니다.
> - 질문 답은 리플레이 상한을 지키지 않으므로 "(전체 제공 데이터)" 표시를 유지해 주세요.
>
> **외부 데이터 제외(11/01 결정) — 리플레이 통일 뒤**
> - 앱 알림은 리플레이(`replay.v_alerts`)에서 읽습니다. 리플레이 알림에는 **일별 실적 API 대조 알림(`SOURCE_MISMATCH`)이 처음부터 없습니다**(`watt_data.replay.alerts`). 그래서 일반 모드용 새 알림 적재본은 만들지 않습니다(11/01 양세윤 동의).
> - **비상 경로(`WATT_REPLAY_MODE=off`)에서 `monitoring.alerts`를 읽을 때만** `SOURCE_MISMATCH`를 뺍니다(지금 적재 39건 → 29건, 확인 요청 18·정보 11). 보고서 계약(4절)이 이 유형을 거부하므로, 빼지 않으면 비상 경로에서 그 기간 보고서 생성이 실패합니다. 기준일·알림 출처를 주는 basis 함수 한 곳에서 처리하면 됩니다.
> - 비상 경로의 효율 저하일(`LOW_EFFICIENCY`)은 재적재하지 않고 "미적용"으로 둡니다.
> - 비상 경로의 알림 상세(A3)에서 외부 API에서 온 필드를 보이지 않습니다:
>   - `facility.solar_api_code`, `facility.plant_monthly`
>   - `summary.solar_api_status_counts`
>   - `daily[].solar_api`
>   - `sources`의 API 수집본
>   - `comparison_text`·`limitations`의 API 문장
>   - `alarms.py`의 `NOTES["SOURCE_MISMATCH"]`도 지웁니다.
> - 리플레이 알림 상세에는 이 필드들이 처음부터 없습니다(제공 데이터만으로 만듦).

## 7. #78 요청 항목 정리

| 항목 | 내용 | 처리 |
|---|---|---|
| B-10 | 월간 보고서 `body`에 합계 행·지역별 설비 수 | **취소.** 새 본문 계약으로 대체(`kpis`·`hq_table`·`facilities`) |
| B-11 | L3 `GET /api/logs/{query_id}`에 `error: {error_code, message}` | 결정 필요(FE). 권장: **유지**(검증로그 상세에서 시스템 오류 칸에 필요) |
| B-12 | L3 `blocked.last_draft`(마지막 시도 응답) | 결정 필요(FE). 권장: **후속**(없으면 그 줄을 숨김) |
| B-15 | Q1 응답 `alternatives`(대안 질문 문장) | 결정 필요(FE). 권장: **후속**(채점과 무관, 없으면 버튼을 숨김) |

## 8. 일정 (11/01 양세윤 회신 반영)

**be 작업 순서(회신):** DB·의존성 → 상태 → 보고서(주간·HTML) → 알림 → 보고서(월간·backfill) → 설비 → PDF → 홈

| 날짜 | data(어채은) | be(양세윤) | 함께 |
|---|---|---|---|
| 11/02 오전 | 계약 v1.0 확정, #63 병합 준비 | DB·의존성: DB 변경 PR(`report_db_change.sql` + 권한 점검 패치), WeasyPrint 의존성 | DB 계약 이주영 확인, 이주영 합의(결정 1~3), 멘토 확인("추정 정산단가") |
| 11/02 | `build_report_body` 주간, 리플레이 읽기 함수, **#63 병합(18:00 전)** | 상태(`replay.v_clock`), 보고서 주간·HTML, 저장 함수 | |
| 11/02 저녁 | — | **공용 replay 설치 + app 표 배포(보고서 DB 변경 포함) 한 번에** | #63이 늦으면 #63의 `replay_schema.sql` 재적용 → reset(답장 2번) |
| 11/03 | 월간·13개월·공통 설비, 리플레이 알림 재구성 | 알림(리플레이), 월간 저장, `report-backfill`, 실행 기록 조회 | 18:00 코드 동결(v1.0 태그). 의존성 변경은 태그 전에 채점 드라이런 |
| 11/04 | 미래 자료·독립 재계산 테스트 | 설비(리플레이 상한), 서버 PDF, 홈 | |
| 11/05 | — | 새 환경 리허설 | 데모 녹화 |

## 9. 홈 화면: 요약 API 요청과 설비 목록 질문

근거는 FE 홈 개편 제안(어채은, 저장소 밖 공유)과 11/01 결정이다. 화면은 FE PR #91. 일정은 보고서(2~8절) 다음, P2다.

### 9-1. `GET /api/dashboard/summary?date=YYYY-MM-DD` (신규 요청)

**기준일**
- 홈의 SMP·기상 카드는 **전일** 기준이다. 전일 = 자료 기준일(`as_of_date`)의 전날 = 공개 상한(`public_until`).
- `date`를 생략하면 이 날짜다. SMP와 기상은 같은 날짜를 쓴다. 공개 상한 뒤 날짜는 422 `out_of_range`.
- 화면은 "전일 SMP · YYYY-MM-DD"처럼 날짜를 같이 보이고, "현재·오늘·실시간"이라는 말은 쓰지 않는다(용어집 4행: 예보·실시간 자료 없음, 11 가이드라인 3절).

**출처: 채점 경로 도구는 바꾸지 않고 DB를 읽는다**
- `get_smp`·`get_weather`를 바꾸면 도구 선언 해시가 달라지고(모델 재학습 영향) 11/03 동결에 걸린다.

| 경로 | SMP(시간별·일) | 기상 |
|---|---|---|
| **리플레이(기본)** | `replay.v_smp_hourly`·`replay.v_smp_daily` | `replay.v_weather_daily` |
| 비상(off) | `provided.smp_hourly`·`provided.smp_daily`(active load) | `provided.weather_daily`(active load) |

- 조회 함수는 data(어채은)가 `watt_data.db.repository`에 더한다(알림 조회와 같은 방식). be는 그 함수를 부른다.
  - **들어감(P3-D06):** `repository.get_dashboard_summary(conn, mode="replay", day=None, load_id=None)` → 아래 응답 모양 그대로(dict).
    비상 경로는 `mode="normal", load_id=<get_active_load() 결과>`(적재 확인 `require_load`는 알림 조회처럼 be가 먼저).
    `day` 생략 = 공개 상한. 공개 상한 뒤 = `DashboardRequestError`(`.code == "out_of_range"`, 422),
    리플레이 초기화 전 = `ReplayNotInitializedError`(503). 기준일·SMP·기상을 SQL 문 하나로 읽는다.
- 공용 replay 설치는 11/02 저녁이다(회신). 그 전에는 로컬에서 `WATT_REPLAY_MODE=on`으로 붙인다.
- 출처는 리플레이면 `replay_generation`, 비상 경로면 `load_id`를 한 요청 안에서 고정해 응답에 남긴다.

**응답** — 예시(가짜 값): `contract/dashboard_summary_fake.json`. FE PR #91의 홈이 이 모양을 읽는다(`fe/src/api/queries.js` `fetchDashboardSummary`, 목업 `fe/src/api/mockHome.js`). 404·405·501이면 화면은 "준비 중"으로 비워 둔다.
- `data_basis`, `requested_date`
- `smp`: `status`, `date`, 주간평균, KPX 일가중평균, 전일 대비 차이, 최고·최저 값과 정산시간 배열(동률이면 전부), 24개 시간별 값, `source`
- `weather`: `status`, `date`, 관측소, 마지막 제공일, 항목별 값 + 결측 사유, `source`
- 자료 없음은 정상 상태 `no_data`로 준다. 2026년 기상은 제공 02에 없지만, 2026-01-01~2026-08-31은 기상청 API 보완값을 `status=ok` + `supplement`(출처·집계 규칙·관측 시간 수)로 준다(DEC-20261103-01). 제공 02 값이면 `supplement=null`. 보완 범위에도 없으면 `no_data` + `NO_WEATHER_2026`. `last_available`은 제공 02 기준이다(보완값은 셈하지 않음). 조회 실패는 오류로 구분한다. 한 카드가 `no_data`여도 다른 카드는 그대로 준다.
- 전일 차이·최고·최저는 be/data가 계산하고 FE는 표시만 한다.

**SMP 시간 표기(README 37행)**
- SMP 시간 열은 구간이 끝나는 시각이다(`07시` = 06:00~07:00). 응답의 시간은 정산시간 1~24 그대로 주고, 화면이 "정산시간 19시(18:00~19:00)"로 보인다.
- `SMP_주간평균_07to18` = 06:00~18:00 구간 평균. 기상의 07~18시(관측 시각 기준)와 다르다.

### 9-2. 설비 목록 — 회신 받음(11/01)

**결정(양세윤 회신):** 목록과 용량은 `/api/facilities`에서 받고, 리플레이 시계 기준으로 자른다. 표시 이름은 FE 정의를 유지한다.

**답장으로 보탤 것**(`01_…` 답장 4번)
- 자르는 규칙은 보고서와 같게 한다: 기준일까지 첫 기록이 있는 설비(기간 안에 행이 없어도 포함), 용량 = 기준일 이하 마지막 기록. 응답에 **용량 기록일** 칸을 더한다.
- 같은 규칙이 보고서(CSV, data)와 API(DB, be) 두 곳에 구현되므로, 같은 날짜에서 결과가 같은지 테스트 하나를 둔다.

**처음 물었을 때 상황(기록)**
- #78은 설비 8기를 FE 코드에 고정했다(`fe/src/lib/facilities.js`). 11/01 BE 회신 때 "설비 표시명은 FE 정의를 유지하고 `/api/facilities`의 이름 필드는 쓰지 않는다"로 정했다(#78 `fe/handoff/팀원_전달사항.md` 1절).
- 홈 개편 제안은 `/api/facilities` 응답으로 바꾸자고 한다.
- `/api/facilities`는 고정 공개 상한 기준으로 용량·`data_start`·`data_end`를 준다(`routes_catalog.py:78`). 리플레이 상한은 아직 적용되지 않는다.
- 보고서는 "보고서 종료일까지 첫 기록이 확인된 설비"를 따로 쓴다(2-2절).

**여쭸던 것(회신으로 1·2·3 모두 답 받음)**
1. 설비 체크박스·칩 목록을 FE 고정값으로 둘까요, `/api/facilities`로 바꿀까요?
2. `/api/facilities`를 쓴다면, 리플레이 중에는 기준일까지 기록이 있는 설비만 주고 용량도 그날까지의 마지막 기록으로 잘라 줄 수 있을까요? 지금 그대로 쓰면 리플레이 2025년 시점에 BR-PV06·07과 2026-04 용량이 보입니다.
3. 설비 표시명의 출처는 어디로 할까요? (FE 정의 / `metadata.facility_crosswalk`)

### 9-3. 새 화면(보관함·검증로그)에서 나온 요청 — 11/01

FE PR #91에서 보관함·질문과 근거·검증로그 목록·상세를 새로 그렸다. 목록 응답에 없는 칸은 지금 "—"로 둔다.

| API | 지금 목록 칸 | 요청 |
|---|---|---|
| `GET /api/documents` (D1) | `id, category, format, report_kind, title, author, is_auto, can_delete, created_at` | 목록 항목에 **`answer_scope`**(대상 설비·기간)를 더해 주세요. 화면 "대상 기간" 칸용. 보고서면 `body.period`와 같은 값 |
| `GET /api/logs` (L2) | `query_id, at, question, user, model, result, latency_s, documents_count` | 목록 항목에 **`status`**(answered·partial·refused)와 **`answer_summary`**(앞부분만 잘라도 됨)를 더해 주세요. 화면 "답 상태"·"답변" 칸용 |

- 정렬 인자는 요청하지 않는다(화면에서 정렬 아이콘을 뺐다).
- FE는 PDF 실패를 브라우저 인쇄로 숨기지 않도록 고쳤다(2-3절). 404·405·501은 "be 연결 뒤 제공", 그 밖은 "만들지 못함"으로 보이고 인쇄는 별도 버튼이다.
- "이 문서로 질문"은 Q1 `references`(`{type: report|scrap, id}`)로 보내고 `scope`는 함께 보내지 않는다(be `queries.py` 규칙과 같음).

### 9-3. SMP 현황 `GET /api/smp/overview?smp_kind=&start=&end=&facility_ids=`

화면 명세 S1(`fe/design-ref/v0/spec/01_화면기준_API명세초안_v2.1.md` 110·450행)의 경로·인자를 따른다. 홈 요약(9-1)처럼 채점 경로 도구는 쓰지 않고 DB를 읽는다.

- **들어감(P3-D07):** `repository.get_smp_overview(conn, mode="replay", smp_kind="weekday_avg", start=None, end=None, facility_ids=None, load_id=None)` → 응답 모양 그대로(dict). 비상 경로는 9-1과 같이 `mode="normal", load_id=…`.
  - `smp_kind`: `weekday_avg`·`kpx_weighted`·`simple_avg`·`max`·`min` → 03 `SMP_주간평균_07to18`·`SMP_일가중평균_KPX`·`SMP_단순평균`·`SMP_최대`·`SMP_최소`. 모르는 값은 `ValueError`(be는 Literal로 먼저 막는다).
  - 기간 기본값은 fe 기간 선택기의 "최근 완료월"과 같다: 둘 다 생략 = 최근 완료월(공개 상한이 그달 말일이면 그달, 아니면 전달, 자료 시작 뒤 끝난 달이 없으면 그 달 1일 ~ 공개 상한), 끝만 주면 그 달 1일부터, 시작만 주면 공개 상한까지. `SmpOverviewRequestError`(422): `.code` = `out_of_range`(시작·끝이 공개 상한 뒤이거나 시작이 제공 데이터 시작 2023-11-01 전, be 질문 API와 같은 규칙) · `bad_period`(시작 > 끝) · `unknown_facility`(공개 자료에 없는 설비). 리플레이 초기화 전 = `ReplayNotInitializedError`(503).
  - 기준일·일별·시간별·정산을 SQL 문 하나로 읽는다(리플레이 진행 중에도 섞이지 않음).
- **응답** — 예시(가짜 값): `contract/smp_overview_fake.json`
  - `data_basis`·`calc_version`·`source`는 9-1과 같은 틀, `request`는 실제로 쓴 종류·열·기간·설비(`null` = 전체)
  - `status`(`ok`|`no_data` + `reason`), `summary`(날짜 단순평균·최고일·최저일(동률이면 이른 날 + `tie`)·관측/빠진 일수)
  - `yoy`: 전년 같은 기간 평균과 증감률. 전년 기간은 1년 전 같은 날부터, 끝날이 그달 말일이면 전년 그달 말일까지(2025-02 → 2024-02-01~02-29). 전년 기간에 빈 날이 있으면 `no_data` + `prev_incomplete`(03은 2023-11-01부터라 2024-11-01 전이 걸리는 기간), 없으면 `no_prev`
  - `daily`·`prev_daily`(전년 같은 기간, 차트 비교선)·`monthly`(기간에 걸친 달, 최고·최저도 고른 종류의 일별 값, `change_pct`는 그 달과 앞 달이 모두 조회 기간 안에 한 달 전체로 들어올 때만)·`top5`·`bottom5`
  - `hourly`: 정산시간 1~24별 평균(시간별 `SMP` 열이라 `smp_kind`와 무관, 9-1 시간 표기와 같음)
  - `settlement`: `smp_kind`와 관계없이 01 `발전량_kWh` × 03 `SMP_주간평균_07to18` 합(`get_settlement`와 같은 값, 04 `추정정산액_원`은 행마다 반올림이라 쓰지 않음). `smp_missing_days`(SMP 없어 뺀 날)·`blank_generation_rows`(발전량이 빈 행, 0으로 치지 않음)·`settlement_basis`(화면이 정산액 옆에 고정할 문구)
  - 값은 반올림하지 않는다. 계산은 data가 하고 be·FE는 표시만 한다.

## 10. 확인한 범위

- 한 것:
  - 계약 스키마·예시 4종 검증
  - DB 변경 SQL: 임시 PG16 16.15에서 main `app_schema.sql` 위에 적용해 시험
  - 시안 HTML: 실제 WeasyPrint 70.0으로 PDF를 만들어 14쪽, 넘침 없음, 한글 글꼴 내장 확인
  - 화면 시안 숫자: 제공 CSV와 대조(v2.1 9-2)
- 안 한 것:
  - 앱 실행, be 코드 변경
  - 공용 DB 적용
  - `build_report_body` 구현(data 작업)
  - 제공 데이터 전용 알림 적재본 생성(data 작업)
  - 실제 값으로 그린 PDF
