# 화면 기준 API 명세 초안

- 상태: **개인 초안 v2**. 팀 `docs/guides/`로 옮기기 전 정리용 (FE가 이 내용으로 개발하므로 옮기면 오희택에게 알린다)
- 작성: 2026-10-30 · 갱신: **2026-10-31 밤 (v2)**: FE 10/31 동결본과 GitHub 실제 구현에 맞춰 다시 씀 · **v2.1**: 데이터 쪽 확장 API 필드 초안 1차(`watt-infra-ref/확장API_필드초안_1차_20261101.md`) 반영 → [[2026-10-31 확장 API 필드 초안 1차 검토]]
- 근거
  - FE: `~/dev/WATT-TF/watt-infra-ref/WATT_1031_FE개발용_최종/` (와이어프레임 33장, `전달/261031_WATT_인프라전달_오희택.md` 4절이 엔드포인트 변경, `md/261030_WATT_개발우선순위.md`)
  - GitHub 기준 (10/31 밤): watt-service `origin/main` `e07e1b9`(#46·#52·#57·#61·#62까지, 11/01 새벽 확인), **PR #55** `feat/be-p3-b01-qa-history` `2c83f3c`(Draft, CI 통과, 충돌 없음), **#57 병합**(알림 조회 DB 어댑터 `watt_data.db`), **PR #63**(P3-D02 효율 저하일, 결정 초안)
  - 06 답 스키마 v0.1, `P1_X03_X05_X06_확정초안.md`(강건재, X06 로그 필드 제안)
  - 데이터: `확장API_필드초안_1차_20261101.md`(어채은, 자료 기준·설비 요약·기상 세 줄·알림 5유형·리플레이 뷰). 리플레이는 **main 병합**(#61·#62, `data/db/admin/replay_schema.sql`: 표 11개·뷰 `v_*` 9개, `watt_app`은 뷰만 읽음)
- **범위 줄이기(10/31 밤):** ERD를 크게 바꾸지 않는 선(`qa_history` jsonb 칸 3개 + `app.documents` 표 1개)에서 화면을 줄인 결과는 [[2026-10-31 ERD 유지 기준 화면 범위 줄이기]]. 아래 표·절은 그 결과를 반영했다(오희택 확인 전)
- 관련: [[2026-10-31 ERD 유지 기준 화면 범위 줄이기]], [[2026-10-31 확장 경로 현황과 백엔드 일정 인계]], [[확장 경로 로그인과 개발 모드]], [[2026-10-30 로그인·사용자별 이력 필요 여부 검토]]
- 관련 task: `P3-B01`(질의·답·보고서 이력, 조회 API) · `P3-B02`(보고서·PDF) · `P3-F01`(이력·추적 화면) · `P3-F02`(알림 → 질의). 알림·현황·SMP API는 **task ID 없음**

### v1(10/30) → v2에서 바뀐 것

| 무엇 | v1 | v2 | 근거 |
|---|---|---|---|
| 질의 방식 | Q1 202 + Q2 1초 폴링, `step` 5단계 | **Q1 동기**(답이 끝나면 응답). `step` 없음, 경과 시간은 FE가 잼, 120초 넘으면 FE가 끊고 시간 초과 카드 | FE Q4 확정(진행 단계 표시 안 함), `/api/ask`가 이미 동기, nginx `proxy_read_timeout 180s` |
| 첨부 | `attachment` 1건 | **`references[]` 최대 3건**(넘으면 422) | FE 4절 Q1 |
| 즐겨찾기·프리셋 F1~F4, rerun Q4, 재점검 실행 A7 | 있음 | **삭제** | FE 4절 |
| 날짜 | `base_date` 하나 | **`data_basis`**(모드·기준일·공개 상한·지표별 마지막 자료일) | DATA 2차 회신 1절 |
| 보관함 | 팀 공용 + `mine=true` 제안 | **`scope=mine\|team`**, 자동 보고서는 모두에게, 본인 것만 삭제 | FE 2절 |
| 기록자·작성자 | 문자열 | `{ name, team }` 객체 + 저장 시점 스냅샷 | FE 2절 |
| 로그인 잠금 | 5분 5회 | **1분 5회**, 429에 `retry_after_s`·`Retry-After` | #55 `f7a7272`·`2c83f3c` |
| EFOS·SMPV 기간 | 월(from·to) | **날짜(시작일·끝일)**, 빠른 선택은 FE가 날짜로 바꿔 보냄 | FE 4절 E·S |

### v2 → v2.1 (데이터 필드 초안 1차)

| 무엇 | v2 | v2.1 | 근거 |
|---|---|---|---|
| 자료 기준 이름 | `base_date`·`latest` | **`as_of_date`·`latest_data_dates`** + 응답마다 **`data_scope`**(어디서·상한 적용 여부·실제 끝날) | 필드 초안 1-1 |
| 상태 확인 | `/api/health`에 `data_basis` | `/api/health`는 그대로, **`GET /api/status`** 새로 | 헬스체크가 10초마다 부름. DB 조회를 넣으면 DB가 잠깐 끊겨도 api가 unhealthy |
| EFOS·SMPV·MINI 읽는 곳 | 제공 CSV + 데이터 도구 | **DB**(`provided.*` / 리플레이 `replay.v_*`) + `watt_data` 화면용 순수 함수 | 필드 초안 7-3. 리플레이 자료·알림이 DB에만 있음 |
| 알림 유형 | 예 3개(`ZERO_VALUE`는 오기) | **5유형** `ZERO_GEN`·`MISSING_ROW`·`SOURCE_MISMATCH`·`UNIT_CORRECTED`·`CAPACITY_CHANGE`. P3-D02(#63)가 들어오면 **6유형**(`LOW_EFFICIENCY`) | 필드 초안 2, DEC-20261031-02(제안) |
| 알림 조회 기간 | 감지 일시 | **발생 기간과 겹침**(제안, 오희택 확인) · 정렬 `period.end` 내림차순 | 일반 모드 39건 감지 시각이 모두 같음 |
| EFOS 칩·타일 | 칩 3종, "n/8", "총 설비 용량" | **설비 상태 6가지**, 분모 = 대상 설비, **"기록 확인 용량"** | 필드 초안 1-2·3 |
| 알림 재점검 | 열 때 자동 | **1차 숨김**(2차 정의는 유지) | 필드 초안 8 |

---

## 0. 공통 규칙

| 항목 | 규칙 |
|---|---|
| 기본 경로 | `/api` 아래. 같은 주소(nginx `/api/` → `api:8000`)라 쿠키가 fetch 기본값으로 오간다 |
| 로그인 | `POST /api/auth/login` → httpOnly 쿠키 `watt_session`(8시간, SameSite=Strict). `/api/health*`·`/api/auth/login`·`/api/auth/logout`을 뺀 모든 API는 로그인 필요, 아니면 401 `unauthenticated`. 화면 개발 중에는 `WATT_AUTH_MODE=dev`(쿠키 없이 `WATT_DEV_USER`로 기록) → [[확장 경로 로그인과 개발 모드]] |
| 작성자·처리자 | 저장하는 기록(질의, 스크랩·보고서, 알림 처리·담당자 기록)은 **로그인한 사용자**를 서버가 채운다. 본문으로 사용자를 받지 않는다. 이름·소속은 그 시점 값을 스냅샷으로 함께 남긴다(`qa_history`의 `user_login`·`user_name`·`user_team`과 같은 방식) |
| 이름 | JSON 키 snake_case. 상태·유형은 영문 코드, 한글 라벨은 FE `fe/src/lib/labels.js` |
| 날짜 | 날짜 `YYYY-MM-DD`, 시각 ISO 8601 `+09:00`. **만든 시각은 서버 실제 시각**(리플레이 중에도) |
| 기간 인자 | 모든 화면 `start`·`end`(YYYY-MM-DD). 빠른 선택([전일]·[최근 1주]·[최근 1달]·[최근 분기]·EFOS [당월])은 FE가 날짜로 바꿔 보낸다. 자료 날짜 화면(EFOS·SMPV·d_search, **ALARMS 발생 기간**)은 공개 상한 기준, 실제 시각 목록(DOCUS·LOGS)은 서버 오늘 기준. ALARMS를 발생 기간으로 바꾸는 것은 제안(오희택 확인) |
| 설비 ID | `^(BR\|SB)-PV[0-9]{2}$`. 여러 개는 쿼리 반복 `?facility_id=BR-PV01&facility_id=SB-PV02` |
| 목록 | `?page=1&size=10` → `{ "items": [...], "page", "size", "total", "total_all" }`. `total_all`(필터 없이 센 수)로 COM_05 A(처음부터 빔)·B(조건 결과 없음)를 가른다 |
| 오류 | `{"detail": {"error_code", "message", "retry_after_s"?}}` (#55 `ErrorBody`). 코드: `bad_request`(400/422) · `unauthenticated`(401) · `invalid_credentials`(401) · `forbidden`(403) · `not_found`(404) · `out_of_range`(422, 공개 상한 밖) · `too_many_references`(422) · `conflict`(409) · `too_many_attempts`(429) · `history_unavailable`(503) · `not_implemented`(501) |
| 값 없음 | 0으로 채우지 않고 `null`. FE가 "–"·"결측" |
| 숫자 출처 | 모든 수치는 `watt_data` 결과(질문 = 도구, 화면 = 행 목록 입력 순수 함수·알림 함수). be는 행을 읽어 넘기고 응답에 붙이기만 한다. LLM은 문장만 |
| 채점 경로 | `/api/ask`·`run_batch`·`watt_ai.core` 계약은 바꾸지 않는다. 화면용 필드는 바깥 봉투에만 둔다(06 스키마 `additionalProperties: false`) |

### 자료 기준 `data_basis` · `data_scope` (DATA 2차 회신 1절, 필드 초안 1-1)

두 묶음으로 나눈다. 이름은 데이터 쪽 필드 초안을 따른다. 06 답·도구 결과(`ToolResult`)에는 넣지 않고 be 응답의 바깥 메타로만 둔다.

- **`data_basis`** = 지금 시계. `GET /api/status`와 자료를 보여 주는 응답(M·E·S·A·D2)에 공통
- **`data_scope`** = 이 응답이 실제로 어디서 언제까지 읽었나. 자료 응답마다(Q2·L3 포함)

```json
"data_basis": {
  "mode": "normal",                 // normal | replay
  "as_of_date": "2026-09-01",       // 기준일 D. 일반 고정, 리플레이는 replay.v_clock.as_of_date
  "public_until": "2026-08-31",     // 공개 상한 D-1. 볼 수 있는 끝, "자료 기준 ~[날짜]"
  "replay_generation": null,        // 리플레이 세대(reset마다 +1). 일반 모드 null
  "latest_data_dates": { "generation": "2026-08-31", "smp": "2026-08-31", "weather": "2025-12-31" }  // public_until 이하에서 행이 있는 마지막 날. 행이 없으면 null
},
"data_scope": {
  "source": "db",                   // db(활성 적재) | replay(replay.v_*) | files(제공 CSV 전체, 질문 경로)
  "cap_applied": true,              // 서버가 public_until 상한을 걸었나
  "data_until": "2026-08-31",       // 이 응답에 쓴 자료의 실제 끝날
  "load_id": "d3074d6d…",           // source = db일 때만
  "replay_generation": null         // source = replay일 때만
}
```

| 경로 | `source` | `cap_applied` | `data_until` |
|---|---|---|---|
| 일반 모드 EFOS·SMPV·MINI·알림 | `db` | `true`(be가 `<= public_until`을 건다) | `2026-08-31` |
| 리플레이 EFOS·SMPV·MINI·알림(`replay.v_*`) | `replay` | `true`(뷰가 상한 이하만 준다) | `public_until` |
| 질문하기 답(Q1·Q2·L3) | `files` | `false`(채점 경로라 상한을 못 건다, 동결 전 그대로) | `2026-08-31` |

- **FE 표시 규칙:** `cap_applied == false`이고 `data_until > public_until`이면 "자료 기준 ~2026-08-31 (전체 제공 데이터) · 모의 수집". 일반 모드 질문 답은 둘이 같아 붙지 않는다
- `public_until`을 넘는 기간을 명시적으로 요청하면 422 `out_of_range`. 기본값(기간 없음)은 서버가 `public_until` 기준으로 정한다
- 모드 판정: `WATT_REPLAY_MODE=on`이고 `replay.v_clock`에 세대가 있으면 `replay`, 아니면 `normal`. on인데 `reset` 전이면 `normal` + `GET /api/status`의 `replay.ready: false`
- 리플레이 표·뷰는 main에 있다(#61). 공용 `watt_poc` 설치(DB 계약 승인 뒤, 11/03 예정) 전에는 `mode: "normal"` 고정. 각자 PC(`watt_local`)에서는 `make db-replay-init` 뒤 데이터 쪽 SQL로 시험할 수 있다

### 공용 코드표

| 코드 | 값 |
|---|---|
| 질의 결과 `state` | `done` · `blocked`(재시도 2회 뒤 검증 실패) · `failed`(시스템 오류) · `clarify`(되묻기, **2차**). 진행 중은 FE 상태라 서버 값 없음 |
| 오류 구분 `error_code`(failed) | `llm_unavailable`(모델 연결 실패) · `timeout` · `other_error` — ai가 구분해 줄 수 있는지 확인 필요(AI전달 4절). 지금은 `not_implemented`·`schema_invalid`·`other_error` |
| 답 상태 | 06 `status`: `answered` · `partial` · `refused` |
| 선택 문서 `references[].type` | `report` · `scrap` · `alarm` · `smp` · `efos` |
| 알림 유형 `type` | **5유형**: `ZERO_GEN`(발전량 0 기록) · `MISSING_ROW`(발전량 행 누락) · `SOURCE_MISMATCH`(일별 실적 API와 값 다름) — `level` 확인 요청 / `UNIT_CORRECTED`(단위 보정 구간) · `CAPACITY_CHANGE`(설비용량 기록값 변경) — `level` 정보. 일반 모드 14·4·10·6·5 = 39건, 리플레이는 `SOURCE_MISMATCH`를 만들지 않음(끝까지 가면 4유형 29건). 라벨은 `type_label`. **곧 6유형:** `LOW_EFFICIENCY`(효율 저하일, `level` 확인 요청, 원인 미확인) 제안(P3-D02 #63). 일반 모드 39 → 49건 예상, 공용 DB 재적재, 리플레이 `replay.alerts` 유형 CHECK에도 추가. **be·FE는 유형을 코드에 고정하지 않는다**(라벨은 `type_label`, 필터 목록은 응답에서) |
| 알림 감지 근거 `detection_basis` | `evidence_build`(일반 모드: 근거 생성 시각 하나, 알림별 감지 시각 아님) · `replay_reset`(리플레이 초기화로 한 번에 생김) · `replay_advance`(리플레이 날짜 진행 중 생김) |
| 알림 처리 상태 | `unconfirmed` · `in_progress` · `done` |
| 재점검 공통 결과 `recheck.result` | **2차.** `no_new_version`(기준 같음) · `unchanged`(새 날짜를 봤지만 사건 같음) · `changed`(사건 기간·일수·끝남 확인이 바뀜, **원본 수정이라는 뜻 아님**) · `check_failed`. 1차는 `reserved.recheck = null`, 화면에서 숨김 |
| EFOS 설비 상태 `facilities[].status` | `value`(0 아닌 값) · `zero`(0으로 기록) · `value_missing`(행은 있고 값이 빔) · `missing_row`(기간 안인데 행 없음) · `before_period` · `after_period`(설비 기간 밖). 앞 둘은 "기록"(분자), 앞 넷은 대상(분모). FE 칩 = 자료 있음 · 0값 · 결측(값 결측+행 없음) · 기간 밖. 가동 여부 판정 아님 |
| 문서 구분 `category` | `question` · `efos`(현황) · `alarm` · `smp` |
| 문서 형식 `format` | `scrap` · `report` |
| 보고서 종류 `report_kind` | `weekly` · `monthly` · `quarterly` · `incident` · `smp` · `questions`(DOCUMENT 템플릿) |
| 로그 결과 `result` | `pass` · `retry_pass` · `blocked` · `refused` · `failed` |
| SMP 종류 `smp_kind` | `weekday_avg`(07~18시) · `kpx_weighted` · `simple_avg` · `max` · `min` |

---

## 1. 엔드포인트 한눈에 (구현 상태 · 1차 범위)

- **GitHub**: ✅ main · 🟡 PR #55(11/02 병합 예정) · ⬜ 없음 · 🧩 데이터 함수는 있음(be 라우터만 필요)
- **FE**: 오희택 개발우선순위의 P0·P1·P2
- **1차**(동결 11/03 18:00까지 제안): **실제** = 실제 API로 연결 · **목업** = FE 목업 JSON 그대로 시연(화면은 그대로) · **삭제**

| # | 메서드·경로 | 화면 | GitHub | FE | 1차 제안 | task |
|---|---|---|---|---|---|---|
| H1 | `GET /api/health` | (헬스체크·살아 있는지) | ✅ | — | 그대로 | B01 |
| ST1 | `GET /api/status` | 1분마다 상태 점·공개 상한 | ⬜ | P0 | **실제**(normal 고정부터) | B01 후속 |
| H2 | `GET /api/health/deps` | (점검용) | 🟡 | — | 실제 | B01 |
| AU1 | `POST /api/auth/login` | LOGIN | 🟡 | P0 | 실제 | B01 |
| AU2 | `POST /api/auth/logout` | COM_01 팝업 | 🟡 | P0 | 실제 | B01 |
| C1 | `GET /api/me` | COM_01 | 🟡 | P0 | 실제 | B01 |
| — | `POST /api/ask` | (채점 계약 확인용) | 🟡 | — | 유지 | B01 |
| — | `GET /api/history` · `/{id}` | (점검용 임시) | 🟡 | — | 유지(Q3·L2·L3로 대체) | B01 |
| Q1 | `POST /api/queries` | n/d/r_search, 추가 질문, COM_04 | ⬜ (`/api/ask`가 바탕) | P0 | **실제** | B01 후속 |
| Q2 | `GET /api/queries/{query_id}` | answer 카드 복원 | ⬜ | P0 | **실제** | B01 후속 |
| Q3 | `GET /api/queries?mine=true&limit=4` | 최근 조회 내용 | ⬜ | P1 | **실제** | B01 후속 |
| ~~Q5~~ | ~~`GET /api/threads/{thread_id}`~~ | answer 새로고침 복원 | — | — | **삭제**(FE 메모리, 범위 줄이기 12) | — |
| L1 | `GET /api/logs/summary` | LOGS 상단 지표 | ⬜ | P0 | **실제** | B01 후속 |
| L2 | `GET /api/logs` | LOGS list | ⬜ | P0 | **실제** | B01 후속 |
| L3 | `GET /api/logs/{query_id}` | LOGS detail | ⬜ | P0 | **실제**(X06 뒤 칸 채움) | B01 후속 |
| D1 | `GET /api/documents` | DOCUS list | ⬜ | P0 | **실제** | B01(보고서 이력)·B02 |
| D2 | `GET /api/documents/{id}` | DOCUS viewer, COM_07 | ⬜ | P0 | **실제** | 〃 |
| D3 | `POST /api/documents/scraps` | 스크랩 전부 | ⬜ | P0 | **실제** | 〃 |
| D4 | `POST /api/documents/reports` | 보고서 제작 전부 | ⬜ | P0 | **실제**(B02 범위만큼) | B02 |
| D5 | `DELETE /api/documents/{id}` | DOCUS ✕ | ⬜ | P1 | **실제** | B01·B02 |
| D6 | `POST /api/documents/bulk-delete` | DOCUS 선택 삭제 | ⬜ | P1 | **실제** | 〃 |
| D7a | `GET /api/documents/{id}/export?format=pdf\|hwpx` | DOCUS 내보내기 ▾ | ⬜ | P0 | 실제(PDF 전부, HWPX는 보고서만) | B02 |
| ~~D7b~~ | ~~`POST /api/exports`~~ (문서 ID 없이) | answer·select·ALARMS·SMPV·EFOS 내보내기 | — | P1 | **삭제** → 브라우저 인쇄(범위 줄이기 15) | — |
| ~~D8~~ | ~~`GET /api/documents/{id}/usages`~~ | COM_03 C 사용 중 경고 | — | P1 | **삭제**(범위 줄이기 9) | — |
| A1 | `GET /api/alarms/summary` | ALARMS 상단 지표 | 🧩 | P2 | 실제 | 미정 |
| A2 | `GET /api/alarms` | ALARMS list | 🧩 `get_alert_list` | P2 | 실제 | 미정 |
| A3 | `GET /api/alarms/{id}` | ALARMS detail, COM_04 2단계 | 🧩 `get_alert_detail`·`_period_comparison`·`_facility_comparison` | P2 | 실제(재점검 칸 1차 숨김) | 미정 |
| ~~A4·A5·A6~~ | ~~처리 상태 변경·담당자 기록·모두 확인~~ | ALARMS | — | P2 | **삭제**(`alarm_status`·`alarm_notes` 안 만듦, 범위 줄이기 1·5) | — |
| A9 | `GET /api/alarms/new?since=` | COM_04 토스트 | ⬜ | P2 | 실제(`replay_advance`만). 읽음은 FE 브라우저 | 미정 |
| ~~A10~~ | ~~`POST /api/alarms/{id}/read`~~ | COM_04 [확인] | — | P2 | **삭제**(브라우저에서만, 범위 줄이기 7) | — |
| ~~C3~~ | ~~`GET /api/badges`~~ | 상단바·축소 버튼 숫자 | — | — | **삭제**: 상단바 숫자 없음, 축소 버튼 숫자는 FE가 셈(범위 줄이기 6·7) | — |
| C2 | `GET /api/facilities` | 설비 체크박스·칩 | 🧩 `list_facilities` 도구 | P1 | 실제(얇음) | — |
| M1 | `GET /api/mini/smp` | MAIN·MINI | ⬜ DB 조회 + 데이터 함수 대기 | P2 | 목업 → 여유 있으면 실제 | — |
| M2 | `GET /api/mini/weather` | MAIN·MINI | 〃 | P2 | 〃 | — |
| E1 | `GET /api/plants/overview` | EFOS | 〃(`facility_summary` 함수 제안됨) | P2 | 〃 | — |
| E2 | `GET /api/plants/{facility_id}` | EFOS 상세 | 〃(`weather_gaps` 함수 제안됨) | P2 | 〃 | — |
| S1 | `GET /api/smp/overview` | SMPV | 〃 | P2 | 〃 | — |
| S2·S3 | SMP 상·하위, 시간대 패턴 | SMPV 2차 | ⬜ | — | 삭제(2차) | — |
| ~~Q4~~ | ~~rerun~~ | | | | 삭제(FE 4절) | |
| ~~F1~F4~~ | ~~즐겨찾기·프리셋~~ | | | | 삭제(FE Q8·4절) | |
| ~~A7~~ | ~~재점검 실행~~ | | | | 삭제(열 때 자동) | |
| ~~A8~~ | ~~알림 삭제~~ | | | | **삭제**(범위 줄이기 2) | |

**정리:** 범위 줄이기 뒤 be가 새로 만드는 표는 `app.documents` 하나다. FE P0 흐름(질문 → 답 → 스크랩·보고서 → 보관함 → 검증로그)은 모두 `app` 스키마 위의 be 일이다. `qa_history`가 이미 있어서 Q·L은 작고, D는 표부터 새로 만들어야 해서 가장 크다. A는 알림 함수가 있어 라우터만 붙이면 된다. E·S·M은 v2.1에서 DB 조회로 바뀌어 데이터 쪽 순수 함수를 받은 뒤 붙인다. 모두 FE에서는 P2다.

---

## 2. 공통 · 로그인

### H1 `GET /api/health` (로그인 불필요) — 그대로
`{ "status": "ok", "answer_schema": "0.1" }`. compose 헬스체크가 10초마다 부르므로 DB 조회를 넣지 않는다.

### ST1 `GET /api/status` (로그인 필요) — 새로
```json
{
  "data_basis": { "mode": "replay", "as_of_date": "2024-12-16", "public_until": "2024-12-15", "replay_generation": 1,
                  "latest_data_dates": { "generation": "2024-12-15", "smp": "2024-12-15", "weather": "2024-12-15" } },
  "replay": { "ready": true, "updated_at": "…", "last_run_id": "…" }
}
```
- FE가 화면을 열어 두는 동안 1분마다 부른다. 상단바 색 점(초록 일반·파랑 리플레이)과 공개 상한을 여기서 다시 읽는다
- 일반 모드는 상수(`as_of_date` 2026-09-01). 리플레이 값은 `replay.v_clock`에서 읽는다. `replay`는 일반 모드에서 `null`
- 빨강 점은 FE가 판정(데이터 API 네트워크 오류·시간 초과·5xx)

### AU1 `POST /api/auth/login` 🟡
```json
요청 { "login_id": "demo3", "password": "…" }
응답 200 { "login_id": "demo3", "name": "이하은", "team": "신재생운영팀" }  + Set-Cookie watt_session
```
- 401 `invalid_credentials`(없는 아이디도 같은 문구) · 429 `too_many_attempts` + `retry_after_s`(같은 아이디 1분에 5회, 계정 단위) · 503(DB 없음)
- FE는 429 문구를 "5분 뒤" 고정 대신 `retry_after_s`로 만든다(오희택에게 전달할 것)

### AU2 `POST /api/auth/logout` → 204 🟡
### C1 `GET /api/me` 🟡 → `{ "login_id", "name", "team" }`, 401이면 LOGIN

### 시연 계정 (FE 1-5절)
demo1~7 = 유저 시나리오 인물(김서진·한정우·이하은·박도윤·서유나 = 신재생운영팀, 정민호 = 전력거래팀, 윤태오 = WATT 서비스 운영). `team` 글자는 띄어쓰기까지 그대로. 비밀번호는 문서에 적지 않고 `make user-add` 때 따로 전달.

### C2 `GET /api/facilities`
```json
{ "items": [ { "facility_id": "BR-PV01", "name": "보령 화력태양광#1", "region": "BR", "capacity_kw": 0,
               "data_start": "2023-11-01", "data_end": "2026-08-31" } ] }
```
`list_facilities` 도구 결과를 그대로 옮긴다.

### ~~C3 `GET /api/badges`~~ — 삭제 (범위 줄이기 6·7)
상단바 알림함 숫자는 빼고, COM_04 축소 버튼 숫자는 FE가 A9로 받은 새 알림 중 안 연 것을 브라우저에서 센다.

---

## 3. 질문하기 (QUESTIONS) · 검증로그 (LOGS)

### 설계 (v2)
- **Q1은 동기.** 지금 `/api/ask`와 같은 흐름(ai 호출 → `qa_history` 저장 → 응답)에 화면 봉투만 씌운다. FE는 요청을 보낸 뒤 "답변 만드는 중" 카드에 경과 시간을 직접 세고, 120초가 넘으면 요청을 끊고 시간 초과 카드를 띄운다. nginx는 이미 180초
- 이유: `qa_history`는 추가만 하는 표(`answer` XOR `error_code` 제약)라 "진행 중" 행을 두려면 표를 바꿔야 한다. 진행 단계 표시가 없어졌으니 비동기로 갈 이유가 없다
- Q2는 저장된 결과를 다시 읽는 용도(새로고침·LOGS에서 이동)
- `/api/ask`는 06 원본만 돌려주는 지금 계약 그대로 둔다

### Q1 `POST /api/queries` → 200
```json
{
  "question": "BR-PV01 0값 기간과 같은 날 다른 7기 발전량 비교해줘",
  "scope": { "facility_ids": ["BR-PV01"], "period": { "start": "2025-09-01", "end": "2025-09-30" } },
  "references": [ { "type": "alarm", "id": "ZERO_GEN-BR-PV01-2025-09-16" } ]
}
```
| 필드 | 화면 | 규칙 |
|---|---|---|
| `question` | 전부 | 1~4096자 |
| `scope` | d_search | 설비·기간. `period.end`가 `public_until`을 넘으면 422 `out_of_range` |
| `references[]` | r_search·r_search_c·COM_04 3단계·SMPV·EFOS [질문하기] | **최대 3건**, 넘으면 422 `too_many_references`. `scope`와 같이 오면 422. SMP 조건은 `{ "type": "smp", "smp_kind", "start", "end" }`, 현황은 `{ "type": "efos", "facility_ids", "start", "end" }` |

응답 = Q2와 같은 모양.

**ai에 넘기는 방법 (Q3 쟁점, ai 답 대기):** 지금 `AgentPort.ask(query_id, question)`는 질문 문자열만 받는다. ai 답이 오기 전에는 FE 대비책대로 **be가 조건을 문장으로 질문 앞에 붙여** 넘긴다: `"[조건] 설비 BR-PV01 · 기간 2025-09-01 ~ 2025-09-30. [질문] …"`. 선택 문서는 제목·구분·범위만 붙인다. 원래 질문·`scope`·`references`는 `qa_history`에 따로 저장해 LOGS에서 그대로 보이게 한다.

### Q2 `GET /api/queries/{query_id}`
```json
{
  "query_id": "7d0c…", "history_id": 42,
  "state": "done",
  "elapsed_ms": 18200,
  "question": "…", "scope": null,
  "references": [ { "type": "alarm", "id": "…", "title": "BR-PV01 · 6일 연속 0값", "status": "ok" } ],
  "answer": { "...06 답 원본..." },
  "blocked": null,
  "error": null,
  "document_ids": [],
  "data_scope": { "source": "files", "cap_applied": false, "data_until": "2026-08-31" }
}
```
| `state` | 화면 | 채워지는 칸 |
|---|---|---|
| `done` | 답변 카드 | `answer`. 상태 칩 `answer.status`, 재시도 `answer.meta.retry_count` |
| `blocked` | 답변 차단 카드 | `blocked: { "retry_count": 2, "reason": "…", "rule_errors": [...] }`. 막힌 이유 문장은 ai가 줄 수 있는지 확인 중(AI전달 4절) |
| `failed` | 시스템 오류 카드 | `error: { "error_code", "message" }` |
| `clarify` | 되묻기 카드 | **2차** |

- `qa_history` 행 → `state`: `answer` 있음 → `done` / `error_code = schema_invalid` → `blocked` / 그 밖의 `error_code` → `failed` (`schema_invalid`가 "재시도 2회 뒤 차단"과 같은 뜻인지 ai 확인)
- `document_ids`는 이 질의에서 만든 스크랩·보고서(`app.documents.source`로 찾음)
- `data_scope`는 질문 경로라 늘 `files · false`. 리플레이 중이면 FE가 `GET /api/status`의 `public_until`과 비교해 "전체 제공 데이터" 표시를 붙인다

### Q3 `GET /api/queries?mine=true&limit=4`
`{ "items": [ { "query_id", "question", "answer_summary", "status", "created_at" } ] }` — `mine=true`면 `qa_history.user_id` = 로그인 사용자.

### L1 `GET /api/logs/summary?start=&end=`
```json
{ "total": 0, "pass_rate_pct": 0, "first_pass": { "count": 0, "pct": 0 }, "retry_pass": { "count": 0, "avg_retry": 0 },
  "blocked": 0, "refused": 0, "failed": 0, "latency_s": { "avg": 0, "max": 0 } }
```

### L2 `GET /api/logs`
쿼리: `result`(반복) · `model` · `q`(질문) · `start` · `end`(질의 일시, 서버 오늘 기준) · `page` · `size`. `route` 필터는 **Q11 회의 뒤**(FE는 숨김).
```json
{ "items": [
  { "query_id": "…", "at": "…", "question": "…", "user": { "name": "이하은", "team": "신재생운영팀" },
    "model": "qwen3.5:9b", "result": "retry_pass", "latency_s": 18.2, "documents_count": 1 }
], "facets": { "models": ["…"] }, "page": 1, "size": 10, "total": 0, "total_all": 0 }
```

### L3 `GET /api/logs/{query_id}`
```json
{
  "query_id": "…", "question": "…", "at": "…",
  "user": { "login_id": "demo7", "name": "윤태오", "team": "WATT 서비스 운영" }, "auth_method": "session",
  "result": "retry_pass", "scope": null, "references": [],
  "env": { "model": "…", "ext_llm_model": "qwen3.5:9b", "prompt_version": "…", "latency_ms": 0, "retry_count": 1,
           "data_basis": { "load_id": "…" } },
  "validation": { "schema_ok": true, "figures_traceable": true, "caveats_applied": true, "rule_errors": [] },
  "attempts": [ { "n": 1, "result": "fail", "rule_errors": ["…"], "ms": 0 } ],
  "timing_ms": { "plan": 0, "tools": 0, "compose": 0, "validate": 0 },
  "tool_calls": [ { "tool": "get_generation", "args": {}, "row_count": 180, "expected": { "value": 180, "unit": "일" }, "ms": 0 } ],
  "answer": { "...06, 차단이면 null..." },
  "blocked": null,
  "documents": [ { "id": "doc_62", "category": "question", "format": "report", "title": "…" } ]
}
```
- 지금 `qa_history`로 채울 수 있는 칸: 사용자·`auth_method`·`model`·`prompt_version`·`ext_llm_model`·`validation`·`elapsed_ms`·`answer`
- **X06 뒤에 채울 칸:** `attempts`(X06 `plans[]`+시도별 `rule_errors`), `timing_ms`(`llm_ms`·도구 ms), `tool_calls`(근거 행 수·기대 수). `AgentPort`가 로그 레코드를 함께 넘겨 줘야 한다 → ai와 X06 확정 때 맞춘다. 없으면 FE가 그 표만 숨긴다
- `documents[]` 1건이면 FE가 바로 D2, 여러 건이면 목록

---

## 4. 보관함 (DOCUS) · 보고서 (REPORT · DOCUMENT · SCRAP)

### D1 `GET /api/documents`
| 쿼리 | 화면 |
|---|---|
| `scope` = `mine`(기본) \| `team` | 보기 [내 문서]/[팀 문서]. `team` = 작성 시점 `author_team`이 로그인 사용자 `team`과 같음 |
| `category`(반복) · `format`(반복) | 구분 칩 질문·현황·알림·SMP / 보관형식 스크랩·보고서 |
| `start` · `end` | 생성 일시(서버 오늘 기준) |
| `q` · `page` · `size` | 제목 검색, 페이지 |

```json
{ "items": [
  { "id": "doc_51", "category": "question", "format": "scrap", "report_kind": null, "title": "…",
    "author": { "name": "이하은", "team": "신재생운영팀" }, "is_auto": false, "can_delete": true,
    "created_at": "2026-11-02T15:40:00+09:00" }
], "page": 1, "size": 10, "total": 6, "total_all": 9 }
```
- **자동 보고서**(`is_auto: true`, `author: { "name": "WATT AGENT", "team": null }`)는 `scope`와 상관없이 모두에게 포함, `can_delete: false`
- `can_delete` = 본인 문서이고 자동 보고서가 아님. FE는 이 값으로 ✕·체크를 그린다

### D2 `GET /api/documents/{id}`
```json
{
  "id": "doc_51", "category": "question", "format": "report", "report_kind": "questions", "title": "…",
  "author": { "name": "이하은", "team": "신재생운영팀" }, "is_auto": false, "created_at": "…",
  "data_basis": { "mode": "normal", "as_of_date": "2026-09-01", "public_until": "2026-08-31", "replay_generation": null },
  "data_scope": { "source": "db", "cap_applied": true, "data_until": "2026-08-31", "load_id": "…" },
  "source": { "type": "queries", "query_ids": ["…"] },
  "references": [ { "type": "report", "id": "doc_40", "title": "…", "created_at": "…", "status": "ok" } ],
  "footer": { "report_no": "WATT-20261102-0001", "signature": "a1b2c3d4", "model": "…", "prompt_version": "…", "query_ids": ["…"] },
  "body": { }
}
```
- 머리: "생성 일시 · 작성자 · 자료 기준 ~[`public_until`]", 리플레이 중 만든 문서만 "· 모의 수집". 질문 답에서 온 문서(`data_scope.source = files`)는 0절 표시 규칙
- 만든 때의 `data_basis`·`data_scope`를 `documents.data_basis`(jsonb)에 함께 저장한다. 알림 스크랩·사건 보고서는 `source.alarm_id`와 `replay_generation`이 같이 있어야 다시 찾을 수 있다(알림 ID는 세대 안에서만 같음)
- 꼬리 줄(Q14): 보고서 번호 · 검증 서명(본문 JSON SHA-256 앞 8자리) · 모델 · 프롬프트 버전 · query_id
- `references[].status`: `ok` · `deleted`(원본이 지워짐, COM_07 D-2)
- ~~`changed_inputs`(만든 뒤 바뀐 바탕 자료 주의 줄)~~ 삭제(범위 줄이기 10)
- "데이터 원본 검증"은 `source.query_ids`로 LOGS 상세(Q13)
- 스크랩 `body`: 질문 = 06 답 원본, 알림 = A3 응답 스냅샷, SMP = S1 조건·값, 현황 = E1 조건·값
- 보고서 `body`: v1(볼트 커밋 `7b4e469`의 5절)의 REPORT 6섹션 형식 그대로(`period_unit`·`summary`·`facilities`·`trend`·`weather_stats`·`alarms`·`smp`·`quality`·`data_caveats`). 숫자는 도구 결과만, 기상은 `weather_gaps` 세 줄(6절 정의)

### D3 `POST /api/documents/scraps` → 201
```json
{ "source": { "type": "queries", "query_ids": ["q1", "q2"] } }
{ "source": { "type": "alarm", "alarm_id": "…" } }
{ "source": { "type": "smp", "smp_kind": "weekday_avg", "start": "…", "end": "…" } }
{ "source": { "type": "efos", "facility_ids": [], "start": "…", "end": "…" } }
```
응답 `{ "document_ids": ["doc_60"], "skipped": 1 }` — 답 없는 카드(차단·실패)는 400 대신 **빼고 처리**하고 뺀 수를 준다(COM_06 D-2). 작성자 스냅샷.

### D4 `POST /api/documents/reports`
- 본문은 D3과 같은 `source` + `{ "type": "scrap", "document_id" }`. 질문 묶음 → `report_kind: questions`(DOCUMENT 템플릿), 알림 스크랩 → `incident`
- 저장된 문서는 덮어쓰지 않고 다시 만들면 새 문서
- 문장(요약)은 ai 함수, 숫자는 도구. **B02 범위**라 강건재·이주영과 나눈다. **동기로 만들고 완성된 문서를 한 번에 INSERT**한다(`documents`에 `state` 열 없음, 표는 추가만). 생성이 오래 걸리게 되면 그때 202 + 폴링을 다시 본다

### D5 `DELETE /api/documents/{id}` → 204 · D6 `POST /api/documents/bulk-delete` `{ "ids": [...] }` → `{ "deleted": 2 }`
- 본인 문서가 아니면 403, 자동 보고서는 누구도 403
- 사용 중 경고(COM_03 C·D8)는 삭제(범위 줄이기 9). 지운 뒤 참조 쪽은 `status: deleted`가 되어야 하므로 **실제 삭제 대신 `deleted_at`(소프트 삭제)**

### D7 내보내기
- D7a `GET /api/documents/{id}/export?format=pdf` → `application/pdf`. WeasyPrint(Jinja2 템플릿)로 서버 렌더 → B02
- `format=hwpx`: **넣는다(보고서만).** 개인 시험의 OWPML 직접 작성기(표준 라이브러리)로 만들고, x86 컨테이너에서 확인함(10/31). HWP(바이너리)가 아니라 HWPX. 스크랩은 PDF만. PC 한글 열기 확인이 남음 → [[2026-10-31 ERD 유지 기준 화면 범위 줄이기]] 5절
- D7b 문서 ID 없는 내보내기: 1차는 FE가 화면을 인쇄용 CSS로 `window.print()`(PDF 저장) 하는 대비책을 제안. 서버판은 여유 있을 때 `POST /api/exports { "kind", "payload" }`

### ~~D8 `GET /api/documents/{id}/usages`~~ — 삭제 (범위 줄이기 9)

### 자동 보고서 미리 생성 (FE Q10)
- `make report-seed` (예: 2026년 6·7·8월 월간 + 2분기 분기): D4와 같은 생성 함수를 한꺼번에 돌리고 `is_auto = true`, `author_user_id = NULL`, 작성자 `WATT AGENT`로 저장
- 담당·범위는 회의안건 3(be 저장·명령 / ai 문장 / 데이터 대상 기간). D4가 먼저다

---

## 5. 알림 (ALARMS · COM_04)

### 바탕: 데이터 함수 (PR #57, `from watt_data.db import repository as db`)
| 함수 | 쓰는 API |
|---|---|
| `get_active_load(conn)` | 요청마다 한 번, 그 요청 안에서만 |
| `get_alert_list(conn, load_id, filters)` — `facility_id`·`type`·`level`·`start`·`end` | A1·A2·A9 |
| `get_alert_detail(conn, load_id, alert_id)` | A3 머리·`daily`(제공값 vs 원천값) |
| `get_alert_period_comparison(…, days=7)` | A3 `comparisons[before_after]` |
| `get_alert_facility_comparison(…)` | A3 `comparisons[peers_same_day]` |

- 목록 함수는 페이지를 주지 않는다 → **페이지는 be가 메모리에서**(최대 39건). 처리 상태는 1차에서 없다(범위 줄이기)
- 필드 초안 1-5로 항목에 네 칸이 더해진다: `end_confirmed`(끝날 다음 날이 공개돼 사건이 끝났음을 확인했나, `false`면 "진행 중(다음 날 미공개)") · `detected_at`(UTC) · `detection_basis` · `updated_at`(리플레이에서 기간이 마지막으로 늘어난 시각)
- **알림 원천이 둘이다.** 일반 = `monitoring`(#57 함수), 리플레이 = `replay.v_alerts`·`v_alert_days`. 같은 응답 모양을 주는 리플레이용 조회 함수를 데이터 쪽에 요청함(필드 초안 검토 4절)
- 알림 ID = `유형-설비ID-시작일`. 리플레이에서는 **세대 안에서만** 같다(`reset`마다 새 세대). 리플레이 알림은 기간이 늘어나도 ID·`detected_at`은 그대로이고 `period.end`·`affected_days`·`updated_at`만 바뀐다

### A1 `GET /api/alarms/summary`
```json
{ "data_basis": { "…": "0절" }, "data_scope": { "…": "0절" },
  "total": 39,
  "by_type": { "ZERO_GEN": 14, "MISSING_ROW": 4, "SOURCE_MISMATCH": 10, "UNIT_CORRECTED": 6, "CAPACITY_CHANGE": 5 },
  "by_level": { "확인 요청": 28, "정보": 11 },
  "top_facility": { "facility_id": "BR-PV01", "count": 0 } }
```

### A2 `GET /api/alarms`
쿼리: `type`(반복) · `level` · `facility_id`(반복) · `start` · `end`(**발생 기간과 하루라도 겹치면 포함**) · `q`(설비 코드·요약) · `page` · `size`. 정렬 `period.end` 내림차순
```json
{ "data_basis": { "public_until": "2026-08-31" },
  "items": [ { "id": "…", "type": "ZERO_GEN", "type_label": "발전량 0 기록", "level": "확인 요청",
               "facility_id": "BR-PV01", "facility_name": "…", "period": { "start": "…", "end": "…" },
               "affected_days": 6, "end_confirmed": true,
               "detected_at": "2026-10-21T06:38:36Z", "detection_basis": "evidence_build", "updated_at": null } ],
  "page": 1, "size": 10, "total": 0, "total_all": 0 }
```

### A3 `GET /api/alarms/{id}`
- v1 모양 유지, 바뀐 것만:
  - `recheck`: **1차는 `null`, 화면(DATA 7 재점검 칸) 숨김.** 일반 모드는 늘 "새 버전 없음"이라 시연 가치가 적다. 2차 정의는 0절 코드표
  - `end_confirmed`·`detection_basis`·`updated_at`은 A2와 같음. 일반 모드 감지 시각은 "근거 생성 시각"으로 표시(알림별 감지 시각처럼 보이지 않게)
  - `SOURCE_MISMATCH`는 "저장 근거 기준 불일치 · 최신 재확인 미실시"
  - `status`·`history`(담당자 기록)·`check_log_id` 없음(범위 줄이기 5)
  - [데이터 원본 검증] 칸 없음(Q13)

### ~~쓰기 A4 · A5 · A6 · A10~~ — 삭제 (범위 줄이기 1·5·7)

`alarm_status`·`alarm_notes`·`alarm_reads`를 만들지 않으므로 아래는 1차에서 뺀다. A2·A3 응답에서도 `status`·`assignee`·`history`를 뺀다. A1 지표는 조회 기간 알림 수·유형별 수·가장 최근 감지일·알림 많은 설비로 바꾼다. 아래는 2차용 기록으로만 둔다.

- A4 `PATCH /api/alarms/{id}` `{ "status": "in_progress" }` → 갱신된 A3
- A5 `POST /api/alarms/{id}/notes` `{ "status": "done", "memo": "…" }` → 기록자 = 로그인 사용자 + 스냅샷
- A6 `POST /api/alarms/confirm-all` `{ "filter": {…A2 조건…} }` → `{ "updated": 12 }`. 현재 필터의 미확인 전부(다른 페이지 포함) → 확인 중 + 읽음. 확인 창 건수는 A2 `total`
- A10 `POST /api/alarms/{id}/read`

### A9 `GET /api/alarms/new?since=` (남김)
`{ "items": [ { "id", "type", "facility_id", "summary", "detected_at" } ], "server_time": "…" }` — `since`는 FE가 마지막으로 받은 `server_time`. 읽음은 서버에 저장하지 않는다.
- **`detection_basis = replay_advance`이고 `detected_at > since`인 알림만.** 초기화(`replay_reset`)로 한꺼번에 생긴 과거 알림과, 기간만 늘어난 알림(`updated_at`)은 토스트 대상이 아니다
- 일반 모드는 알림이 고정이라 늘 빈 목록

---

## 6. 메인 · 발전소 현황 · SMP (DB 조회 + 데이터 순수 함수)

응답 예시 JSON은 v1(볼트 커밋 `7b4e469`의 3·6·8절)에 있고 아래 표의 변경만 반영하면 된다. **FE P2라 1차는 목업 유지, 여유 있으면 붙인다.**

**읽는 곳(v2.1):** 일반 모드 `provided.*`(활성 적재, be가 `<= public_until`) / 리플레이 `replay.v_*`(현재 세대·상한 이하만, 열은 `provided.*`와 같고 `load_id` 대신 `generation`). 같은 SQL에서 표 이름만 바꾼다. 계산은 데이터 쪽 **행 목록 입력 순수 함수**(`watt_data`)를 be가 부른다(이름·입력은 데이터 쪽이 줌). 질문하기의 CSV 도구 경로와는 따로다.

| API | 바뀐 것 (FE 4절 + 필드 초안) | 데이터 함수 |
|---|---|---|
| M1 `/api/mini/smp?date=` | 그대로. 기본 `public_until`. 동점 시각은 FE가 24칸으로 계산 | SMP 일·시간 |
| M2 `/api/mini/weather?date=` | "전일 날씨". `observed_hour` 삭제. 빈 상태용 `data_basis.latest_data_dates.weather`(2025-12-31) | 기상 일 |
| E1 `/api/plants/overview?start=&end=&region=` | 기본 전일. 타일 = 기간 발전량 · **기록 확인 용량**(끝날 기록 설비의 용량 합, 빠진 설비가 있으면 "(행 없음 n기 제외)") · **발전량 기록 설비 n/대상 설비 수**(0 포함, 2026-04-01 전은 6기) · **알림 있는 설비 n**. 설비별 마지막 자료일. `events` = 최근 알림만(`alarm_id`·제목·발생 기간, 처리 상태 없음). 카드 칩 = 설비 상태 6가지(0절). **리플레이에서 `before_period` 설비 카드는 숨긴다**(뒷날 정보 노출 방지). `facility_summary` 아래 | `facility_summary` |
| E2 `/api/plants/{facility_id}?start=&end=` | 비교 = 직전 같은 길이 기간 · 전년 같은 기간(2024-11 이후). 증감률은 같은 설비 구성끼리만, 다르면 두 값·설비 수·유효 일수만. 기상은 `weather_gaps` 세 줄 | 비교 · `weather_gaps` |
| S1 `/api/smp/overview?smp_kind=&start=&end=` | 월 → 날짜. 기본 최근 1달. 추정 정산액 "미완료 [n]일 제외". **`settlement_basis`** 추가: 추정 정산액은 주간평균 SMP(07~18시) 고정이라 `smp_kind`를 바꿔도 안 바뀐다. 문구 "추정 정산액 · 일별 발전량 × 주간평균 SMP(07~18시)의 합"을 SMPV ⑧ 옆에 고정 | SMP · 정산 |

`facility_summary` (E1, 필드 초안 1-2):
```json
{ "date": "2026-08-31",                 // 선택 기간 끝날(기본 public_until)
  "recorded_facilities": 8,             // 그날 발전량 값이 있는 설비(0 포함)
  "eligible_facilities": 8,             // 그날 설비 기간 안의 설비
  "capacity_kw": 7640.77,               // recorded 설비의 그날 용량 합. 행이 하나도 없으면 null
  "capacity_basis": "recorded_rows_on_date",
  "missing_capacity_facilities": [],    // 기간 안인데 그날 행이 없어 용량에서 빠진 설비
  "facilities": [ { "facility_id": "BR-PV01", "status": "value" } ] }
```

`weather_gaps` (E2·REPORT, 필드 초안 1-3): `{ "start", "end", "weather_missing_days", "irradiance_before_start_days", "weather_unavailable_days" }` → "기상 결측 [n]일 (일조·일사 값이 빈 날)" · "일사 관측 시작 전 [n]일" · "기상 자료 미제공 [n]일". 0인 줄은 숨기고, **세 값을 더해 전체 결측일로 쓰지 않는다**(겹칠 수 있음). 적설은 넣지 않는다.

`settlement_basis` (S1): `{ "smp_column": "SMP_주간평균_07to18", "label": "추정 정산액 · 일별 발전량 × 주간평균 SMP(07~18시)의 합" }`

2차 자리 `reserved`(`expected_count`·`expected_unit`·`recheck`·`files_sha256`)는 1차에 모두 `null`.

---

## 7. DB `app` 스키마

| 표 | 상태 | 내용 | 쓰는 API |
|---|---|---|---|
| `users` | 🟡 #55 | `login_id`·`name`·`team`·`password_hash`(scrypt)·`session_version`·`active` | AU·C1 |
| `qa_history` | 🟡 #55 | 질의 1건(추가만): 질문·사용자 스냅샷·`auth_method`·`status`·`error_code`·`answer`·`model`·`prompt_version`·`ext_llm_model`·`tool_calls`·`validation`·`elapsed_ms` | Q1~Q3·L1~L3 |
| `qa_history` 추가 칸 | ⬜ 제안 | `scope jsonb`, `ref_docs jsonb`(`references`는 SQL 예약어), `run_log jsonb`(X06 레코드: 시도·시간·도구) | Q1·Q2·L3 |
| `documents` | ⬜ | `category`·`format`·`report_kind`·`title`·`author_user_id`(자동이면 NULL)·`author_name`·`author_team`·`is_auto`·`data_basis jsonb`·`source jsonb`·`ref_docs jsonb`·`body jsonb`·`footer jsonb`·`created_at`·`deleted_at`(기간·설비는 jsonb 안) | D1~D7a |
| ~~`alarm_status`·`alarm_notes`·`alarm_reads`~~ | **만들지 않음** | 알림 처리 흐름 삭제(범위 줄이기 1·5·7) | — |
| ~~`favorites`·`threads`~~ | 만들지 않음 | 즐겨찾기 삭제, 카드 묶음 복원 삭제 | — |

- **ERD·SQL 초안·권한 점검·smoke 수정·다시 돌릴 테스트·적용 순서는 [[app 스키마 변경안]].** `qa_history` 추가 칸은 `ADD COLUMN IF NOT EXISTS`라 공용 배포 뒤에도 `make db-app-schema` 재실행으로 끝난다 → #55는 고치지 않고 Q·L PR에 넣는다
- `documents`는 `watt_app`에 SELECT·INSERT와 **`deleted_at` 열만 UPDATE**를 준다 → `app_privilege_check.sql`의 표별 기대 권한도 같이 고친다(지금 점검은 `qa_history` SELECT·INSERT, `users` SELECT만 허용)
- `documents.data_basis`(jsonb)에는 만든 때의 `data_basis`와 `data_scope`를 함께 넣는다(v2.1). 표 구조는 그대로
- 표 생성은 #55와 같이 SQL 파일(`infra/db/app_schema.sql`)

---

## 8. 진행 순서 (동결 11/03 18:00 내부 · 11/04 14:00 주최)

| 날짜 | be 작업 | 브랜치·PR | 필요한 것 |
|---|---|---|---|
| 11/01(일) | ① `qa_history` 열 3개 `ALTER`(#55는 그대로) ② **Q1·Q2·Q3·L1·L2·L3** + **ST1 `/api/status`**(normal 고정) + 테스트·OpenAPI | #55 위에 쌓은 새 브랜치(`app.py`·OpenAPI가 겹침), base = #55 | task ID(B01 후속인지) |
| 11/01~02 | ③ **A1·A2·A3·A9**(읽기만) | main에서, #52 → #57 병합 뒤 | #57 병합, 알림 API task ID |
| 11/02(월) | ④ #55·FE 로그인 같은 날 병합 → 공용 배포(백업 → `db-app-schema` → demo1~7 `user-add`) | — | "누가 물었는지" 팀 정책, FE PR |
| 11/02~03 | ⑤ **`app.documents` + D1·D2·D3·D5·D6** | 새 브랜치 | 작성자 스냅샷 규칙(위) |
| 11/03 | ⑥ B02: D4 보고서 생성 + D7a PDF, 범위는 11/02에 강건재·이주영과 나눔 | B02 브랜치 | P2-X01 멘토 답 |
| 여유 | C2, M·E·S 라우터(데이터 순수 함수 받은 뒤), `make report-seed` | — | 데이터 함수 이름·입력 |
| 1차 밖(삭제) | 알림 처리 상태·담당자 기록·모두 확인·알림 삭제·서버 읽음, 사용 중 문서 경고, 바뀐 바탕 자료 주의 줄, 카드 묶음 복원, LOGS 경로 필터, 스크랩 HWPX, D7b 서버판, 되묻기, S2·S3 | — | — |

- 11/01 일정이 인계 노트(알림 조회 API 먼저)와 다르다: FE 우선순위가 **QUESTIONS·LOGS·DOCUS = P0, ALARMS = P2**로 정해졌고, Q·L은 이미 있는 `qa_history` 위라 작다. 알림 읽기는 데이터 함수가 있어 반나절이라 11/01~02에 같이 둔다. P3-F02(알림 → 질의)가 phases 일정에 있으니 A1~A3는 빼지 않는다

## 9. 쟁점 · 확인할 것 (v2)

| # | 쟁점 | 상태 · 제안 | 누구 |
|---|---|---|---|
| Q1 | 로그인 | ✅ 안 2, #55 | — |
| Q2 | 공개 상한 밖 | ✅ 422 `out_of_range`, 기본값 서버, `data_basis` | — |
| Q3 | 설비·기간·선택 문서를 ai에 넘기기 | ai 답 대기. 그 전에는 be가 조건 문장을 질문 앞에 붙임(채점 경로 변경 없음) | 강건재·이주영 |
| Q4 | 진행 표시 | ✅ 없음 → **Q1 동기** | — |
| Q5~Q8 | 날씨·숫자 두 개·없는 개념·즐겨찾기 | ✅ FE 3절대로 | — |
| Q9 | PDF·HWP | PDF = 서버 Jinja2 + WeasyPrint(B02). **한글은 HWPX로 보고서만**(x86 컨테이너 확인 10/31). 남은 것: PC 한글 열기, 양식(UI 키트형 vs 속보형) | 회의안건 4(11/02) |
| Q10 | 자동 보고서 | ✅ 미리 생성, `make report-seed`. 담당·범위 | 회의안건 3 |
| Q11 | LOGS 경로 필터 | 회의(11/02). FE 숨김. be는 `route` 칸만 비워 둠 | 회의안건 1 |
| Q12 | `attempts[]`·`timing_ms` | X06 확정 초안(강건재)에 `plans[]`·`llm_ms`는 있음, 시도별 `rule_errors`는 없음 → 추가 요청. `AgentPort`가 로그 레코드를 넘기는 방식도 함께 | ai·양세윤(X06) |
| Q13·Q14 | 원본 검증·꼬리 줄 | ✅ FE 3절대로 | — |
| N1 | Q1 동기 vs 비동기 | **제안: 동기**(FE에 알림. FE 목업이 202·폴링이면 바꿔야 함) | 오희택 |
| N2 | `qa_history` 추가 칸(`scope`·`ref_docs`·`run_log`)을 언제 넣나 | ✅ #55는 그대로, Q·L PR에서 `ADD COLUMN IF NOT EXISTS`(배포 뒤 재실행 가능). [[app 스키마 변경안]] | 양세윤 |
| N3 | 감지 일시·재점검 판정 필드 | ✅ 필드 초안 1차: `detected_at`·`detection_basis`·`updated_at`·`end_confirmed`, 재점검은 2차. [[2026-10-31 확장 API 필드 초안 1차 검토]] | — |
| N4 | `blocked` = `schema_invalid`인지, 모델 연결 실패·시간 초과 구분 코드 | AI전달 4절 | ai |
| N5 | 새 API들의 task ID(Q·L은 B01 후속? 알림·문서는?) | task ID는 직접 만들지 않음 → PM·팀 | 양세윤 → 팀 |
| N6 | 범위 줄이기 15건 동의 + 목업으로 남길 화면(EFOS·SMPV·MINI) | 디스코드로 전달(문안은 노트에 두지 않음) | 오희택 |
| N7 | 알림 화면: 유형 5개를 어떻게 보일지(필터 5개 / `level` 묶음), 조회 기간을 **발생 기간**으로, `end_confirmed` "진행 중" 표시 | 제안. [[2026-10-31 확장 API 필드 초안 1차 검토]] 2-3 | 오희택 |
| N8 | EFOS: "기록 확인 용량", 분모 = 대상 설비, 리플레이 기간 전 설비 숨김, 재점검 칸 숨김 | 제안. [[2026-10-31 확장 API 필드 초안 1차 검토]] 2-4·2-5 | 오희택 |
| N9 | 화면용 순수 함수 범위(EFOS·SMPV 계산 전체?), 리플레이 알림을 #57과 같은 모양으로 주는 함수 | 데이터 쪽에 물음. [[2026-10-31 확장 API 필드 초안 1차 검토]] 4절 | 어채은 |
| N10 | 리플레이 CLI 실행 위치·`WATT_REPLAY_DATABASE_URL`, `request_step` 없어짐에 따른 권한 점검 정리 | 인프라(내 몫). [[2026-10-31 확장 API 필드 초안 1차 검토]] 5절 | 양세윤 |

## 10. 다음에 할 것

- [ ] 오희택에게 v2 차이 알리기: Q1 동기·`references` 422 코드·429 `retry_after_s`·`can_delete`·`data_basis`·1차 목업 범위(N1·N6)
- [ ] ai: Q3(조건 넘기기)·Q12(`attempts` 시도별 `rule_errors`)·N4를 X06 확정과 함께
- [x] 데이터 필드 초안 1차 받음 → v2.1 반영(이 명세 0·1·2·3·4·5·6·7절)
- [ ] 데이터에 답장: 필드 초안 "답이 필요한 것" 1~4(검토 노트 7절 답안) + N9 질문
- [ ] 오희택: N7·N8
- [x] N2 정함: #55는 그대로, `qa_history` 열 3개는 Q·L PR(DB 수정·테스트는 [[app 스키마 변경안]])
- [ ] 11/01 Q·L 브랜치 시작(#55 위에 쌓음)
- [ ] 오희택: 내보내기 메뉴 "한글(HWPX)"은 보고서에만, 스크랩은 PDF만
- [ ] 확정되면 팀 `docs/guides/`로 옮기고 OpenAPI(`contracts/api/openapi.json`)는 코드에서 자동 생성
