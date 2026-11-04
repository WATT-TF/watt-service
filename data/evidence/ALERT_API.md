# 알림 조회·비교 함수 — 서버 연결용 설명

작성: 2026-10-21. 대상: 서버·프런트 담당. 데이터 담당이 만든 조회·비교 함수의 입력·반환 형식, 단위, null 의미, 상태값, 오류 방식을 정리함.

## 1. 무엇을 하는가

| 함수 | 읽는 것 | 내용 |
|---|---|---|
| `get_alert_list`, `get_alert_detail` | `data/evidence/results` 생성 결과 | 알림 목록, 알림별 날짜 근거·수집 출처·한계 |
| `get_alert_period_comparison` | 생성 결과 + 제공 00·01 | 사건 전 N일 · 사건 기간 · 사건 후 N일의 제공 발전량 상태 |
| `get_alert_facility_comparison` | 생성 결과 + 제공 00·01 | 사건 날짜에 다른 설비들의 제공 발전량 상태 |

- **조회·비교 함수는 실행 시 외부 API를 호출하지 않음.** 기존 알림의 발생 여부, 원인, 근거 문장은 다시 판정하지 않고 `data/src/watt_data/evidence/build.py` 실행 시점의 결과를 그대로 전달함.
- **단, 비교 함수는 제공 00·01을 읽어 요청 구간의 일별 상태(값 있음·0값·값 결측·행 없음·설비 기간 밖), 기대·유효 일수, 발전량 합계를 실행 시 따로 계산함.** API 값은 쓰지 않으며, 근거표를 만들 때와 같은 00·01인지 SHA-256으로 확인함.
- 원인은 판정하지 않음(`cause_status`는 항상 "원인 미확인"). 구간 간 증감률도 계산하지 않음.

| 생성 결과 파일 | 내용 |
|---|---|
| `build_info.json` | `build_id`, 생성 시각, 입력 00·01·02의 경로와 SHA-256(`inputs`), 사용한 수집본과 검증 결과, 효율 저하일 판정 상태 건수(`low_efficiency`) |
| `alerts.json` | 알림 49건(현재, 효율 저하일 10건 포함). 각 알림에 `build_id`, `해당일자`, `한계`, `근거_출처키`. 효율 저하일에는 `detail`(10절) |
| `low_efficiency_status.jsonl` | 01 행마다 효율 저하일 판정 상태 1줄(6,506줄, 10절). 1차에는 DB에 적재하지 않음 |
| `gen_evidence_daily.jsonl` | 설비·일자별 판정 1줄씩(6,516줄) |
| `facility_crosswalk.csv` | 설비별 출처 이름·코드 |

## 2. 함수

```python
from watt_data.evidence.alert_query import get_alert_list, get_alert_detail
from watt_data.evidence.alert_compare import get_alert_period_comparison, get_alert_facility_comparison

get_alert_list(filters=None, results_dir=None) -> dict
get_alert_detail(alert_id, results_dir=None) -> dict
get_alert_period_comparison(alert_id, days=7, results_dir=None, input_dir=None) -> dict
get_alert_facility_comparison(alert_id, results_dir=None, input_dir=None) -> dict
```

명령행으로도 확인할 수 있음(저장소 루트에서):

```bash
uv run python -m watt_data.evidence.alert_query list --facility-id SB-PV01 --level "확인 요청"
uv run python -m watt_data.evidence.alert_query detail MISSING_ROW-SB-PV01-2024-12-12 --out detail.json
uv run python -m watt_data.evidence.alert_compare period MISSING_ROW-SB-PV01-2024-12-12 --days 7
uv run python -m watt_data.evidence.alert_compare facility MISSING_ROW-SB-PV01-2024-12-12
```

`filters` (`get_alert_list`)

| 키 | 형식 | 의미 |
|---|---|---|
| `facility_id` | 문자열 또는 목록 | 예: `"SB-PV01"` |
| `type` | 문자열 또는 목록 | `MISSING_ROW`, `ZERO_GEN`, `SOURCE_MISMATCH`, `CAPACITY_CHANGE`, `UNIT_CORRECTED`, `LOW_EFFICIENCY` |
| `level` | 문자열 | `확인 요청` 또는 `정보` |
| `start`, `end` | `YYYY-MM-DD` | 알림 기간과 하루라도 겹치면 포함 |

정의되지 않은 필터 키는 `ValueError`.

입력 00·01 경로(비교 함수): `input_dir` 인자 → `WATT_POC_INPUT` 환경변수 → `build_info.json`에 기록된 경로 순으로 찾음. 서버가 다른 위치에서 실행되면 `WATT_POC_INPUT`으로 지정.

서버 경로 제안: `GET /alerts`, `GET /alerts/{alert_id}`, `GET /alerts/{alert_id}/comparison/period?days=7`, `GET /alerts/{alert_id}/comparison/facilities`. 재점검(`POST /alerts/{id}/rechecks`)과 보고서(`GET /alerts/{id}/report`)는 다음 단계.

## 3. 오류

| 예외 | 언제 | 서버 응답 제안 |
|---|---|---|
| `AlertNotFoundError` (KeyError) | 없는 알림ID | 404 |
| `ValueError` | 알 수 없는 필터 키, `days`가 1~31 정수가 아님 | 400 |
| `BuildMismatchError` | `build_info.json`·`alerts.json`·JSONL의 `build_id`가 다름(다른 실행 결과가 섞임) | 503 + "근거 재생성 필요" |
| `EvidenceIntegrityError` | 알림의 해당일자 근거가 JSONL에 없음 | 500 |
| `InputMismatchError` | 00·01 파일이 근거표 생성 때와 다름(해시 불일치) 또는 `build_info`에 입력 해시 없음 | 503 + "입력 변경, 근거 재생성 필요" |
| `InputNotFoundError` | 00·01 파일을 찾을 수 없음 | 503 |

## 4. 생성 버전

- `build_id`: 근거표를 만든 실행 하나의 ID(예: `20261021T063836Z-3672598b` = 생성 시각 + 입력·수집본 해시 8자리). 다시 생성하면 바뀜.
- 세 파일의 `build_id`가 같을 때만 결과를 돌려줌. 비교 함수는 여기에 더해 00·01 해시가 `build_info.inputs`와 같은지 확인함(`input_check`).
- 모든 응답에 `schema_version`, `build_id`, `generated_at`(근거표 생성 시각)이 들어감. 화면 표시·보고서 저장 시 함께 남기기를 권장.
- `schema_version`: `alert_list/0.1`, `alert_detail/0.1`, `alert_period_comparison/0.1`, `alert_facility_comparison/0.1`. 필드를 바꾸거나 지우면 올림. 하위 호환인 필드 추가는 유지(2026-11-01 상세의 `detail` 추가, 버전 유지).
- 파일이 바뀌면(수정 시각 기준) 자동으로 다시 읽음.

## 5. 숫자와 단위

- 발전량 kWh, 용량 kW. JSON 숫자(정수 또는 소수)로 전달.
- 내부 계산·대조는 Decimal로 하고, JSON으로 내보낼 때 원래 값과 같은 숫자인지 확인함.
- **JSON 숫자는 표시·전달용임.** 읽는 쪽의 부동소수점 표현까지 정확하다고 보장하지 않으므로, 조회 결과를 다시 정밀 계산의 원본으로 쓰지 말 것(원본은 제공 01).
- `filedata_api[].generation_raw`는 **버전별 원본 값 그대로**임. 2025-01~06은 그 기간을 포함하는 버전(_20250831·_20260831)에서 1,000배로 기록되어 있고, **_20250831 버전은 2025-07~08에도 1,000배 기록**이 있음(최신 _20260831에서는 07~08월이 kWh). **화면에서 임의로 ÷1,000 보정하지 말 것.** 보정된 값은 `provided.generation_kwh`(01)를 씀.

## 6. null의 의미

**null의 이유는 같은 객체의 `status`로 판단함.** null을 0으로 바꾸지 말 것. 서버에서 null→0 변환 금지, 프런트에서도 `value || 0`이나 `value || '-'`처럼 쓰면 0과 null이 섞이므로(`0 || '-'`는 `-`가 됨) `value ?? '-'`처럼 null만 따로 처리할 것.

제공 01(`provided`, 비교 함수의 `days[]`)

| `status` | `generation_kwh` | 뜻 |
|---|---|---|
| `행 없음` | null | 그 설비·일자의 제공 01 **행 자체가 없음**(누락). `raw_generation`·`capacity_kw` 등도 null |
| `값 결측` | null | 행은 있으나 발전량 값이 비어 있음. `capacity_kw` 등은 값이 있을 수 있음 |
| `0값` | 0 | 행과 값이 실제로 있고 값이 0 |
| `값 있음` | 숫자 | 0이 아닌 값 |
| `설비 기간 밖` (비교 함수만) | null | 그 설비의 데이터 대상 기간이 아님. 누락 아님 |

그 밖의 null

| 필드 | null인 경우 |
|---|---|
| `solar_api.generation_kwh`, `filedata_api[].generation_raw` | 그 출처에서 값을 얻지 못함(이유는 같은 객체의 `status`·`unavailable_reason`). **0과 다름**. 값이 0이면 숫자 0으로 옴 |
| `solar_api.nonzero_hours` | 행이 없어 시간값을 셀 수 없음 |
| `match` | 수치 비교를 하지 않음(양쪽 중 한쪽에 값이 없음) |
| `capacity_change` | 그날 용량 기록값 변경 없음 |
| `combined` | 합산 비교가 아님(값이 있으면 예: `SB-PV01+02 합산`) |
| `scope.start` | 적용 범위 시작일이 메타데이터에 없음 |
| 비교 함수 `sum_kwh` | 구간에 값이 있는 날이 없음. **0이 아님**. 사유는 `not_comparable_reason` |
| 비교 함수 `days[].in_alert` | 사건 구간이 아님(이전·이후 구간) |

## 7. 상태값

`provided.status` (제공 01). 비교 함수의 `days[].status`도 같은 값에 `설비 기간 밖`이 더해짐.

| 값 | 의미 |
|---|---|
| `값 있음` | 0이 아닌 발전량(음수 포함). **운영 정상 판정이 아님** |
| `0값` | 0 kWh로 기록됨 |
| `값 결측` | 행은 있으나 값이 비어 있음 |
| `행 없음` | 설비 기간 안인데 행이 없음(누락) |
| `설비 기간 밖` | (비교 함수만) 00의 그 설비 기간시작~기간종료 밖. 누락이 아님 |

`filedata_api[].status`, `solar_api.status` (API 판정)

**주의: `값 있음`은 출처마다 뜻이 다름.**

| 출처 | `값 있음`의 뜻 |
|---|---|
| 제공 01 (`provided.status`) | 발전량이 있고 0이 아님 |
| API (`filedata_api[].status`, `solar_api.status`) | 그 날짜 **행이 조회됨**. 발전량은 0일 수 있음(예: 누락 사건 6일은 `solar_api.status=값 있음`, `generation_kwh=0`) |

프런트는 상태 레이블을 출처별로 해석하고 **반드시 발전량 값과 함께 표시**할 것. API의 `값 있음`을 녹색 "정상 운영"으로 표시하면 안 됨. 어느 상태도 운영 정상 판정이 아님.

| 값 | 의미 | `comparable` |
|---|---|---|
| `값 있음` | 그 날짜 행이 조회됨(값은 0일 수 있음) | true |
| `미반환` | 정상 응답이고 확정 범위 안인데 그 날짜 행이 없음 | true |
| `대상 기간 밖` | 적용 범위 밖. `scope.confirmed=false`면 버전명 기준 임시 범위 | false |
| `범위 미확정` | 행이 없고, 그 날짜가 적용 범위에 드는지 확정할 수 없음 | false |
| `API 오류 응답` | 그 요청 칸이 오류코드(02)로 끝남. 이 응답만으로 데이터 부재를 판단하지 않음 | false |
| `수집 미완료` | 정상 수집본이 없음 | false |
| `설비 미지원` | 그 API에 대상 설비가 없음 | false |

**`comparable`은 "그 출처에서 행이 있는지 없는지 판정할 수 있는가"(존재 판정 가능 여부)**임. 수치 비교 가능 여부가 아님.
- `미반환`은 행이 없다는 것은 확인되지만 비교할 값이 없음.
- `값 있음`이어도 제공 쪽 값이 없으면(행 없음·값 결측) 수치 비교를 하지 않음.
- **수치 비교 결과는 `match`로 판단함.** `match`는 양쪽 값이 모두 있을 때만 채워짐: `일치` / `다름` / `API 0`(API는 0, 제공은 0이 아닌 값) / `1,000배`(API 값이 제공 값의 1,000배).
- 비교 기준: `filedata_api[]`는 **제공 원본 값**(`provided.raw_generation`, 1,000배 기록 그대로)과 비교, `solar_api`는 **01 보정값**(`provided.generation_kwh`)과 비교. _20231231 버전의 신보령(`combined`)은 SB-PV01+02 제공 원본 합과 비교.

`sources[].selection_status`: `ok`(최신 수집본이 검증 통과) / `fallback`(최신 재점검 실패, 과거 정상본 사용) / `unavailable`(정상 수집본 없음).

`sources[].coverage_label` — **수집본 전체의 요청 처리 상태**이며, 이 알림의 날짜별 확인 상태가 아님.
- `전체 확인 가능`: 필요한 수집 요청이 모두 정상 응답(00)으로 처리됐다는 뜻. 모든 날짜에 값이 있다거나, 모든 버전의 적용 범위가 확정됐다는 뜻은 아님.
- `부분 확인 가능`: 수집본 안의 일부 요청 칸이 오류 응답으로 끝남(`requests`에 필요·기록·정상·오류 건수. 일별 실적 API는 204칸 중 21칸). **이 알림의 날짜가 조회 실패했다는 뜻은 아님**(누락 사건 6일은 모두 정상 조회됨). `ok`여도 이 경우 화면에 "전체 정상"으로 표시하지 말 것.
- `확인 불가(정상 수집본 없음)`.

화면에서는 두 가지를 나눠 보여줄 것: ① **수집 상태**(`sources[]`: 수집본 ID·시각·`coverage_label`) ② **날짜별 근거 상태**(`daily_evidence[].solar_api.status`·`filedata_api[].status`. 그 날짜가 실제로 확인됐는지는 여기서 판단).

## 8. 반환 구조

모든 응답 공통: `schema_version`, `build_id`, `generated_at`.

### 목록 `get_alert_list()`

```text
schema_version, build_id, generated_at, filters, count,
items[]: alert_id, type, type_label, level, facility_id, facility_name,
         period{start,end}, affected_days,
         evidence_collected_at[]{label, collected_at_kst, coverage_label}
```

### 상세 `get_alert_detail()`

| 필드 | 내용 |
|---|---|
| `schema_version`, `build_id`, `generated_at` | 응답 형식 버전, 생성 실행 ID, 근거표 생성 시각 |
| `alert_id`, `type`, `type_label`, `level` | 알림 식별·유형·구분 |
| `facility{id, name, raw_name, solar_api_code, plant_monthly}` | 설비 정보(대응표 기준) |
| `period{start, end}` | 알림의 시작·종료 범위 |
| `affected_dates[]` | **알림에 실제 포함된 날짜.** 기간 안 모든 날짜라는 보장 없음(예: `UNIT_CORRECTED-BR-PV03`은 기간 181일 중 180일) |
| `summary{affected_days, provided_status_counts, solar_api_status_counts, cause_status}` | 집계와 원인 상태 |
| `observed_fact`, `comparison_text`, `next_action` | 생성 단계 문장 그대로 |
| `detail` | 유형별 추가 값. 고정 결과는 `LOW_EFFICIENCY`만 채우고 나머지 유형은 `{}`. 리플레이는 `CAPACITY_CHANGE`에도 `from_kw`·`to_kw`·`previous_row_date`를 넣는다. 고정과 리플레이가 같은 키를 쓰는 것은 `LOW_EFFICIENCY`뿐(10절) |
| `daily_evidence[]` | `affected_dates` 순서대로 하루씩 |
| `daily_evidence[].provided{status, generation_kwh, raw_generation, capacity_kw, unit_corrected, anomaly_flag, capacity_change}` | 제공 01 |
| `daily_evidence[].filedata_api[]{version, combined, status, status_text, generation_raw, capacity_kw, match, capacity_match, comparable, unavailable_reason, scope{start,end,confirmed,basis}, run_id, collected_at, fallback}` | 원본 파일데이터 API 버전별(최신순) |
| `daily_evidence[].solar_api{status, status_text, generation_kwh, nonzero_hours, match, comparable, code, unavailable_reason, run_id, collected_at, fallback}` | 일별 실적 API |
| `daily_evidence[].evidence_text` | 그날의 근거 문장 |
| `daily_evidence[].summary_text` | 근거표 `근거_요약`(없으면 null) |
| `sources[]{source, label, selection_status, run_id, collected_at, collected_at_kst, coverage_label, requests, latest_run_id, latest_failure_reasons}` | 이 알림에 쓴 수집본 |
| `limitations[]` | 판정 상태에 붙는 고정 한계 문장 |

### 전후 기간 비교 `get_alert_period_comparison()`

| 필드 | 내용 |
|---|---|
| 공통 + `alert_id`, `type`, `type_label`, `level` | |
| `input_check{파일명: {sha256, matches_build}}` | 00·01이 생성 때와 같은지 |
| `facility{id, name, valid_from, valid_to}` | 00의 설비 기간 |
| `window_days`, `affected_dates[]` | 전후 구간 일수, 사건 해당일자 |
| `segments[]` | `before`(시작 전 N일) / `event`(알림 시작~종료) / `after`(종료 후 N일) 순서 |
| `segments[].{name, label, start, end, calendar_days}` | 구간 이름·날짜·달력 일수 |
| `segments[].expected_days` | 설비 기간 안의 날 수(기대 일수) |
| `segments[].valid_days` | 값이 있는 날 수(`값 있음`+`0값`) |
| `segments[].status_counts` | 상태별 일수 |
| `segments[].sum_kwh` | 값이 있는 날만 더한 합계. 값이 있는 날이 없으면 null |
| `segments[].sum_complete` | 기대 일수 전부 값이 있을 때만 true |
| `segments[].not_comparable_reason` | 합계를 그대로 비교할 수 없는 이유(없으면 null) |
| `segments[].days[]{date, in_alert, in_facility_period, status, generation_kwh, capacity_kw, unit_corrected}` | 날짜별. `in_alert`는 사건 구간에서 그 날짜가 알림에 포함되는지 |
| `limitations[]` | 고정 한계 문장 |

**구간 합계는 양쪽 `sum_complete`가 true일 때만 서로 비교할 수 있음.** 함수는 증감률을 계산하지 않음. 누락 사건처럼 사건 구간에 값이 없으면 `sum_kwh=null`, `valid_days=0`, 사유가 돌아옴.

### 같은 날짜 설비 비교 `get_alert_facility_comparison()`

| 필드 | 내용 |
|---|---|
| 공통 + `alert_id`, `type`, `type_label`, `level`, `input_check` | |
| `alert_facility_id`, `dates[]` | 알림 설비, 비교 날짜(= 알림 `affected_dates`) |
| `facilities[]{facility_id, is_alert_facility, valid_from, valid_to, expected_days, valid_days, status_counts, sum_kwh, sum_complete, days[]{date, status, generation_kwh, capacity_kw}}` | 00의 전체 설비(8기) |
| `by_date[]{date, facilities_by_status{상태: [설비ID]}}` | 날짜별로 어떤 설비가 어떤 상태인지 |
| `limitations[]` | 같은 날 여러 설비에 누락·0값이 있어도 공통 원인으로 판정하지 않음 등 |

## 9. 샘플 (`data/evidence/results/samples/`)

- `alert_detail_MISSING_ROW-SB-PV01-2024-12-12.json`: 누락 6일 상세
- `alert_list_SB-PV01.json`: SB-PV01 알림 목록
- `alert_period_comparison_MISSING_ROW-SB-PV01-2024-12-12.json`: 이전 12-05~11 / 사건 12-12~17 / 이후 12-18~24
- `alert_facility_comparison_MISSING_ROW-SB-PV01-2024-12-12.json`: 12-12~17 다른 설비 상태

샘플은 생성 당시 `build_id` 기준임. 근거표를 다시 만들면 `build_id`가 바뀜.

## 10. 효율 저하일 `LOW_EFFICIENCY` (P3-D02, [DEC-20261031-02](../../docs/decisions/DEC-20261031-02-효율-저하일-탐지-기준.md))

- 표시 이름 `효율 저하일`, 구분 `확인 요청`, 원인 상태 `원인 미확인`. "고장"·"이상 원인"이라고 표시하지 말 것.
- 판정: 맑은 날(02 평균전운량 2 이하·강수 0)의 효율 kwh_per_kw_mj가 같은 설비 직전 60일 맑은 날 효율 중앙값의 60% 이하(규칙 `v1`). 같은 설비의 이어지는 후보일은 알림 하나.
- 제공 01·02만 쓴다. API 수집본을 쓰지 않으므로 `근거_출처키`는 `[]`, 상세의 `sources`·목록의 `evidence_collected_at`도 `[]`.
- 판정 함수는 `watt_data.evidence.low_efficiency` 하나이고 리플레이도 같은 함수를 쓴다. 끝까지 진행한 리플레이와 고정 결과의 알림·`detail`·판정 상태가 같다(테스트).

**`detail` 키** — 고정 알림 객체(`alerts.json`, DB `raw_record`)의 `detail`과 리플레이 `replay.alerts.detail`이 같은 키다. 같은 키 보장은 `LOW_EFFICIENCY`만이다. 리플레이 `CAPACITY_CHANGE`의 `detail`은 `{from_kw, to_kw, previous_row_date}`이고 고정 결과의 `CAPACITY_CHANGE`는 `{}`이므로, 다른 유형이 두 출처에서 같은 모양이라고 기대하지 말 것.

| 키 | 형식 | 뜻 |
|---|---|---|
| `rule_version` | 문자열 | `v1` |
| `representative_ratio`, `representative_date` | 숫자, `YYYY-MM-DD` | 묶음 안에서 가장 낮은 비율(효율 ÷ 기준값, 소수 4자리)과 그 날짜. 같으면 이른 날 |
| `data_caveats` | 코드 목록 | 대상일이나 기준값 계산에 실제로 쓴 비교일이 2025-01-01~06-30이면 `UNIT_CORRECTED_2025H1`. 06 스키마와 같은 코드 |
| `prior_alerts[]` | `{alert_id, start, end}` | 알림 시작일 직전 3일 안에 끝난 같은 설비의 `MISSING_ROW`·`ZERO_GEN`. 나란히 보여 주는 사실이며 원인이 아님 |
| `same_day_facilities[]` | 설비ID | 알림 날짜에 같이 후보가 된 다른 설비. 공통 원인으로 표시하지 말 것 |
| `daily[]` | 객체 | 후보일별: `date`, `efficiency`, `baseline`, `ratio`, `comparison_days`, `comparison_zero_days`, `comparison_start`·`comparison_end`(실제로 쓴 첫·마지막 비교일), `cloud`, `rain_mm`, `irradiance_mj`. 리플레이 `alert_days.evidence`도 이 객체 |
| `comparison_text` | 문자열 | 같이 보여 주는 사실 문장(고정 알림의 `비교근거`와 같음) |

- 효율 단위는 kWh/kW/MJ, 소수 6자리로 반올림한 표시값이다. 다시 계산의 원본으로 쓰지 말 것(원본은 제공 01·02).

**판정 상태 `low_efficiency_status.jsonl`** (1차는 결과 파일만. DB 표와 화면 표시는 2차)

| 키 | 뜻 |
|---|---|
| `build_id`, `facility_id`, `date`, `rule_version` | |
| `status` | `candidate`(후보) · `not_candidate`(판정했고 기준 미충족) · `not_judged`(판정하지 않음). "정상"으로 표시하지 말 것 |
| `reason` | `not_judged`일 때만: `no_weather`(02 없음, 2026년) · `not_clear_day` · `no_irradiance` · `no_capacity` · `zero_generation`(기존 `ZERO_GEN`이 맡음) · `generation_missing` · `few_comparison_days`(7일 미만) · `baseline_nonpositive` |
| `efficiency`, `baseline`, `ratio`, `comparison_days`, `comparison_zero_days` | 계산한 만큼만 채우고 나머지는 null |

**비교 함수(전후 기간·같은 날짜 설비)** — `LOW_EFFICIENCY`에도 그대로 동작한다(2026-11-01 확인). 다만 제공 01의 발전량 상태·합계만 보여 주고 효율·기준값은 보여 주지 않는다. 효율은 `detail`에서 읽는다.

be 알림 상세(A3)의 비교 3종에 대한 데이터 쪽 권장(2026-11-02):

| be 비교 | 데이터 함수 | `LOW_EFFICIENCY`에서 |
|---|---|---|
| 전후 기간 `before_after` | `get_alert_period_comparison(days=7)` | 숨김 권장. 날씨·일사를 보정하지 않은 발전량 합계라 효율 저하를 보여 주지 못한다 |
| 직전 같은 길이 `previous_same_length` | 같은 함수, `days` = 알림 달력 일수(최대 31)의 `before` 구간 | 숨김 권장. 이유는 위와 같고, 지금 결과 10건 중 2건은 직전 구간 합계가 알림 구간보다 작아 "직전보다 많이 발전함"으로 읽힌다. 직전 비교는 `detail.daily[]`의 `baseline`(같은 설비 직전 60일 맑은 날 효율 중앙값)·`comparison_days`·`comparison_start`~`comparison_end`가 대신한다 |
| 같은 날 다른 설비 `peers_same_day` | `get_alert_facility_comparison()` | 발전량 합계는 숨김 권장(설비마다 용량이 달라 효율 비교가 아님). 같은 날 같이 후보가 된 설비는 `detail.same_day_facilities`로 보인다. 공통 원인으로 표시하지 말 것 |


## 11. 리플레이 비교 `repository.get_replay_alert_comparisons()` (P3-D08)

리플레이(`WATT_REPLAY_MODE=on`) 알림 상세의 비교 3종. 계산은 8절 함수와 같고 입력만 리플레이 공개 자료(`replay.v_alerts`·`v_alert_days`·`v_generation_daily`, 공개 상한 이하)다. 00 설비 마스터는 서비스 적재본 `provided.facilities`를 읽고, 리플레이 세대를 만든 00과 해시가 다르면 `InputMismatchError`.

`get_replay_alert_comparisons(conn, alert_id, *, load_id=None, before_after_days=7)` → `{generation, as_of_date, public_until, load_id, before_after, previous_same_length, peers_same_day}`

- 세 비교는 be 알림 상세(A3)의 `comparisons`와 같은 모양(비교 응답 머리 칸 `schema_version`·`build_id`·`generated_at`·`alert_id`·`type`·`type_label`·`level`·`input_check`는 뺌). `previous_same_length` = `{window_days, segment}`(알림 달력 일수, 최대 31).
- 리플레이 뷰는 SQL 문 하나로 읽는다. 반환의 `generation`·`public_until`이 그 시점 값이라, 서버는 둘 다 요청 시계와 같은지 확인한다.
- 공개 상한 뒤 날짜는 내보내지 않는다.

| 칸 | 리플레이에서 |
|---|---|
| `before_after.segments[name=after].unpublished_days` | 상한 뒤라 뺀 날 수(0~7). 빠진 날(`행 없음`)로 세지 않음. 1 이상이면 `sum_complete=false`, `not_comparable_reason` = "기준일 뒤 N일은 아직 공개되지 않음…" |
| 빈 이후 구간(진행 중 알림) | `start`·`end` null, `calendar_days` 0, `days` [], `sum_kwh` null, `not_comparable_reason` "기준일 뒤 7일은 아직 공개되지 않음" |
| `peers_same_day.facilities[]` | 설비 기간 시작이 상한 뒤인 설비는 뺌 |
| `valid_to`(두 비교 모두) | 설비 기간 끝이 상한 뒤이면 null |

리플레이를 끝(2026-09-01)까지 진행하면 정적 근거표에도 있는 알림의 비교는 8절 함수 결과와 같다(이후 구간이 데이터 끝을 넘는 알림은 넘는 날만 빠짐). 시험: `data/tests/test_db_replay_compare.py`, PG16 `data/db/test_replay_compare_db.py`.
