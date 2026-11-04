# data/ — watt_data (담당: Data)

> 권장 모델: `query/`·`paths.py`(채점 경로)·caveat 판정은 **Opus**, `evidence/`·`db/` 절차 실행과 문서는 Sonnet.

제공 데이터를 읽고, 계산하고, 근거를 남기는 영역. **import 가능: `watt_contracts`만.**

## 구조

| 위치 | 채점 경로 | 내용 |
|---|---|---|
| `src/watt_data/paths.py` | O | 제공 파일 위치(`WATT_DATA_DIR`) 해석, 00~04 접두어로 파일 찾기, SHA-256 확인 |
| `src/watt_data/query/` | O | 조회·계산 함수(합계·평균·순위·월별·이용률·정산 추정·기상). 결과 = 값 + 근거(filter·columns·row_count) + caveat |
| `src/watt_data/evidence/` | X | 공공 API 대조 근거표·이상 알림 생성과 조회 (`evidence/results/`가 결과물) |
| `src/watt_data/db/` | X | 공용 DB 알림 조회 어댑터 `repository.py`(목록·상세·기간 비교·설비 비교, 운영보고서용 리플레이 알림 스냅샷 `report_alerts.py`, 홈 요약 전일 SMP·기상 `home_summary.py`, SMP 현황 기간 조회 `smp_overview.py`·계산 `smp_stats.py`, 리플레이 알림 상세 비교 `replay_compare.py`). 백엔드가 import 한다. psycopg 연결은 호출 쪽이 넘긴다(설치는 `watt-data[db]`) |
| `src/watt_data/report/` | X | 운영보고서 본문(계약 v1.0, `docs/guides/운영보고서_BE전달/`): `build_report_body`가 제공 00~04를 보고서 종료일로 잘라 본문 JSON을 만들고 검증 3단계(입력 검사·04 행별 대조·집계 연결)를 돈다. 알림은 받은 스냅샷을 종료일 기준으로 다시 센다. DB에 붙지 않는다 |
| `src/watt_data/replay/` | X | 데이터 리플레이: 제공 00~04를 가상 기준일 순서로 `replay` 스키마에 공개하고 공개 자료만으로 알림 5유형(`MISSING_ROW`·`ZERO_GEN`·`CAPACITY_CHANGE`·`UNIT_CORRECTED`·`LOW_EFFICIENCY`, 일별 실적 API 대조 제외) 생성. CLI `python -m watt_data.replay status·advance·reset`(psycopg는 cli에서만), 표 SQL은 `schema.py`가 만든다(`db/admin/replay_schema.sql`) |
| `evidence/` | X | 근거 결과물(`results/`, 생성 스크립트로만 갱신)·`README.md`·알림 API 계약 `ALERT_API.md` |
| `db/` | X | 공용 DB 도구: ETL(`etl.py`)·SQL 스키마·마이그레이션·관리자 스크립트·검증. 단독 스크립트 폴더(unittest). `repository.py`는 `watt_data.db.repository` 진입점 |
| `provided/` | — | 제공 원본을 두는 곳(gitignore). `README.md`·`SHA256SUMS`만 커밋 |

## 목표 모듈 구조 (P1에서 분리)

```
watt_data/query/
├─ common.py         ToolResult·ValueRow·Evidence·Usage·Members 타입, 입력 오류 ToolError, 비교용 순수 함수(차이·비율)
├─ selection.py      기간 해석·지원 범위 자르기, 설비 펼침(ID·이름·본부·설치유형), members 나누기
├─ metrics.py        지표 표(원천 파일·열·06 단위)와 인자 enum. 지표·enum은 이 파일에서만 정의
├─ records.py        도구 하나만 채우는 부가 정보: FacilityRecord(list_facilities)·Refusal(refuse). 다른 모듈을 import 하지 않는다(common이 가져다 씀)
├─ declaration.py    도구 선언 타입(ToolSpec·ToolCall·Tool)과 공통 인자 조각
├─ frames.py         제공 CSV 로딩(1회 로드, 실행 내 메모이제이션), 설비 정보·데이터 기간
├─ export_tools.py   도구 선언 JSON 내보내기(ai 도구 정의·gemma 학습 공용)
├─ tools/
│  ├─ facilities.py  list_facilities
│  ├─ generation.py  get_generation
│  ├─ capacity.py    get_capacity_factor
│  ├─ settlement.py  get_settlement
│  ├─ weather.py     get_weather
│  ├─ smp.py         get_smp
│  ├─ ranking.py     get_daily_ranking
│  ├─ monthly.py     get_monthly_series
│  ├─ conditional.py get_conditional_summary
│  ├─ daily_notes.py 순위·조건부 집계 공용 안내 문장(숫자 없음)
│  └─ refuse.py      refuse
├─ availability.py   지표별 데이터 제공 기간(계산 지표는 입력 교집합, 적설은 행 기준), 지원 기간 전체 기준 제공 기간(supported_span). refuse 대안·D07 판정·outside_span 공용
├─ daily_values.py   항목 하나를 날짜 → 값으로 바꾼다(설비 항목·기상·SMP·효율). 순위·조건부 집계 공용
├─ condition.py      조건 묶음(condition_metric·operator·threshold)으로 조건을 만족한 날 고르기. 순위·조건부 집계 공용
├─ condition_case.py 조건 호출의 판정 경우(대상 쪽 유효 여부 → 조건 쪽 B1~B7, 조건부 근거 합의 v0.5). 판정기가 쓴다
├─ day_counts.py     순위·조건부 집계의 일수(usage.day_counts: candidate·judged·matched·unknown·outside_span, figures 후보)
├─ caveats.py        caveat 조건 함수(README 조건표를 규칙 하나 = 함수 하나로). 적용 시점은 판정기(D07)가 정한다
├─ judgement.py      D07 판정기 judge: 최종 호출 목록 → 호출별 판정·전체 status·caveat(DEC-20261028-04)
└─ registry.py       도구 이름 → 함수·인자 스키마, 도구 선언 JSON 한 벌(ai 도구 정의·gemma 학습이 같은 파일을 쓴다)
```

`calculations.py`(이전 코드)는 도구로 옮긴 뒤 삭제한다.

## 규칙

- `query/`는 LLM을 모른다. 질의 문장을 받지 않고 **구조화된 인자(설비·기간·지표·연산)**만 받는다.
- 계산 규칙은 제공 `README_데이터사전.md`를 따른다(포함 기간, 결측·0 처리, 용량 변경, 2025H1 단위 보정, 기상 중복 제거, 정산 추정식).
- 모든 결과에 근거를 붙인다: `source_file`, 사람이 읽을 수 있는 `filter`, 사용한 `columns`, `row_count`.
- caveat은 조건으로 판정한다. 설비 ID·날짜를 특정 질문에 맞춰 하드코딩하지 않는다.
- 제공 파일은 읽기만 한다. 근거 결과물(`evidence/results/`)은 생성 스크립트로만 갱신한다.
- DB 스키마 소유: `provided`·`metadata`·`monitoring`·`pipeline`. 서비스는 `pipeline.active_load`의 `load_id`만 조회한다.

## 테스트

`uv run pytest data/tests`. DB 도구 테스트는 `uv run python -m unittest discover -s data/db` (DB 접속 테스트는 `DATABASE_URL`·`LOAD_ID`가 없으면 건너뜀). 제공 원본이 필요한 테스트는 `@pytest.mark.needs_data` (원본이 없으면 건너뜀, CI에는 원본이 없다).

## 작업 절차

**계산 함수(도구) 추가·수정** — 조회 9종: `list_facilities`·`get_generation`·`get_capacity_factor`·`get_settlement`·`get_weather`·`get_smp`·`get_daily_ranking`·`get_monthly_series`·`get_conditional_summary` + 거부 `refuse` ([DEC-20261027-04](../docs/decisions/DEC-20261027-04-도구-9종-refuse.md)). 이름·인자·설명을 바꾸면 gemma 재학습이 필요하므로 [스키마 초안](../docs/guides/도구_인자_스키마_초안.md)과 ai 담당 확인을 먼저 거친다
1. `src/watt_data/query/`에 함수를 둔다. 인자는 설비 ID 목록·기간·묶음(일·월·설비)·연산(합·평균·순위)·조건 필터처럼 구조화된 값만 받는다.
2. 결과에 `evidence`(source_file·filter·columns·row_count)와 해당 caveat 판정을 붙인다. 계산 관례(기간 양끝 포함, 이용률 단순평균, 기상 날짜당 1개, NaN 날 제외, 0은 포함)를 따른다.
3. `data/tests/`에 **합성 입력** 테스트를 쓴다(공개 질문 값 금지). 경계: 2025H1 보정 경계일, 일사 시작일, 용량 변경일, 행 없는 날.
4. ai 담당에게 함수 이름·인자를 알린다(ai가 도구로 연결). `make check` → `/run-public`으로 분포 변화 확인.

**근거표·알림 재생성**: `uv run python -m watt_data.evidence.build --input <원본 폴더>` → `data/evidence/results/` 바뀐 파일과 build_id를 PR에 적는다. 공용 DB 재적재는 `make db-load`(인프라와 시간 합의).
