# WATT? — 보령·신보령 태양광 근거형 질의응답 Agent

현업 담당자의 자연어 질의에 제공 데이터(발전량·기상·SMP)만 근거로 답하고, 답을 06 스키마 JSON으로 낸다.
팀 WATT-TF(에임위드 PoC). 리뷰 담당은 `.github/CODEOWNERS`. 영역별 규칙은 각 폴더의 `CLAUDE.md`에 있다 — 그 폴더를 작업할 때 함께 읽는다.

## 과제 불변 규칙 — 어기면 해당 문항 0점

1. **숫자는 코드가 계산한다.** LLM은 서술만 한다. LLM이 만든 숫자를 `figures`·`answer_summary`에 넣지 않는다.
2. **없는 수치는 만들지 않는다.** 데이터가 없으면 `status=partial|refused` + 해당 `data_caveats`.
3. **모든 답은 06 스키마 검증을 통과해야 출력한다** (`contracts/src/watt_contracts/schemas/`).
4. **채점 경로에서 벡터DB·임베딩·RAG·DB 금지.** 채점 경로 = `run_batch.py` → `watt_ai.core` → `watt_data.query`·`watt_data.paths` → `watt_contracts`. RAG·DB는 `watt_ai.ext`·`watt_data.db`(확장 경로)에만 둔다.
5. **질의 문구·query_id로 분기하지 않는다.** 공개 질문 원문·ID·정답값을 코드·프롬프트·예시·테스트에 고정하지 않는다. 평가는 미공개 변형 질의로 한다.
6. **LLM 접속정보(주소·모델·키·temperature)는 환경변수로만 읽는다.**
7. **제공 데이터 밖 기능은 만들지 않는다** (외부 예보 수집, 데이터 버전 관리, REC 계산).

애매하면 멘토 확인 후 `docs/decisions/`에 기록한다(`/dec`). 지금 단계·우선순위는 [`docs/guides/로드맵.md`](docs/guides/로드맵.md), 멘토 확인사항은 `docs/decisions/DEC-20261027-02`. 4·5·6번 일부는 `infra/checks/`가 자동으로 막는다.

## 저장소 지도

| 폴더 | 패키지 | 담당 | 내용 |
|---|---|---|---|
| `contracts/` | `watt_contracts` | 전원 | 06 답변 스키마·예시, 공용 코드표(status·caveat), API 스키마 |
| `data/` | `watt_data` | 어채은 | 제공 데이터 경로·해시 확인, 조회·계산 함수, 근거표·알림, ETL·DB 스키마 |
| `ai/` | `watt_ai` | 강건재·이주영 | `core` 채점 경로(질의 해석·계산 연결·검증·CLI), `ext` 확장(RAG·임베딩), `eval` 평가 도구 |
| `be/` | `watt_be` | 양세윤 | FastAPI. `AgentPort`로 ai 호출, DB `app` 스키마 소유 |
| `fe/` | (npm) | 오희택 | React + Vite. be의 OpenAPI만 사용 |
| `infra/` | — | 양세윤·Infra | DB 초기화·권한, 점검 스크립트, `checks/`(경계·위생 검사) |
| `docs/` | — | 전원 | `decisions/` 결정로그, `guides/` 안내 |

루트의 `run_batch.py`·`pyproject.toml`·`uv.lock`·`docker-compose.yml`·`.env.example`·`README.md`는 **제출 요건**이라 루트에 둔다.

**의존 방향 (역방향 import 금지, 자동 검사):** `watt_contracts ← watt_data ← watt_ai ← watt_be`, fe → be(HTTP만).
영역끼리는 `watt_contracts`의 타입과 각 패키지의 공개 함수로만 주고받는다. 나중에 폴더째 서비스로 떼어낼 수 있게 하기 위해서다.

## 코드 구조 원칙 (확장성·책임 분리)

- **한 모듈 한 책임.** 입출력·흐름 제어·계산·조립·검증·외부 호출을 한 파일에 섞지 않는다. 모듈 **300줄 상한**(`infra/checks`가 검사, 이전 코드 예외는 분할 task와 함께 관리).
- **확장은 추가로, 수정은 최소로.** 새 도구 = `tools/<도구>.py` 1개 + 레지스트리 등록 1줄, 새 caveat = 규칙 함수 1개 + 규칙표 등록, 새 LLM 공급자 = 클라이언트 어댑터 1개. 분기문(`if metric == …`)을 늘려서 기능을 붙이지 않는다.
- **경계는 타입으로.** 영역·모듈 사이는 `dataclass`·`Protocol`·`watt_contracts` 타입으로 주고받는다(dict 임의 키 전달 금지). 외부 의존(LLM·DB·파일)은 인터페이스 뒤에 두고 주입한다 → 테스트에서 가짜로 교체.
- **설정·코드표는 한 곳.** 환경변수는 `config`, enum·단위·caveat 코드는 `watt_contracts`/도구 스키마에서만 정의한다.
- **순수 함수 우선.** 계산·판정은 입력 → 출력 순수 함수로, 부수효과(파일·로그·네트워크)는 바깥 계층(`cli`·`pipeline`)에서만.
- **테스트는 모듈 단위.** 새 모듈은 같은 이름의 테스트 파일을 둔다(`tools/generation.py` → `tests/test_tool_generation.py`).

## 명령

```bash
uv sync                        # 채점 경로만 (평가자와 같은 환경)
uv sync --all-packages         # 전체 개발
make check                     # 경계·위생 검사 + ruff + pytest (PR 전에 반드시)
uv run python run_batch.py --input q.jsonl --output out/   # 1문항 실행
uv run python -m watt_ai.eval.run_public --report out/public.json   # 공개 20건 일괄 실행
```

## 제공 데이터

저장소에 커밋하지 않는다. `WATT_DATA_DIR`(기본 `data/provided/`)에 00~06 파일을 두고, 바이트 일치는 `data/provided/SHA256SUMS`로 확인한다.
제공 파일은 읽기만 한다(hook이 수정을 막는다).

## 모델 선택 (Opus · Sonnet)

원칙: **결과 품질이 조금이라도 달라지는 일은 Opus, 정해진 절차를 실행·요약하는 일은 Sonnet.** 세션 모델은 `/model`로 바꾼다.

| Opus | Sonnet |
|---|---|
| 채점 경로 코드(`ai/core`, `data/query`, `data/paths`, `contracts`) 설계·구현·디버깅 | 명령 실행과 결과 요약: `/check`, `/run-public`, `/handover`(자동 Sonnet) |
| LLM 도구 정의·프롬프트·질의 해석, 검증기·caveat 규칙 | 기존 패턴을 따르는 be API·fe 화면 구현(UI 키트 사용) |
| 수치 불일치·실패 원인 분석, 판정기준 해석 | compose·Makefile·CI 수정, 의존성 추가, 린트 수정 |
| 영역 경계를 넘는 구조 변경, `contracts` 변경 | 문서 정리·서식, 커밋·PR 본문, 로그·리포트 정리 |
| 결정로그 작성 `/dec`, 서브에이전트 `rule-auditor`·`data-verifier`(자동 Opus) | DB 적재 절차 실행(`make db-*`) |
| 새 화면·새 API의 **설계**(어떤 화면·엔드포인트가 필요한지) | — |

- 지금 세션 모델이 위 표와 다르면 **작업을 시작하기 전에 한 줄로 알린다**(예: "채점 경로 작업이라 Opus 권장"). 사용자가 그대로 하라면 진행한다.
- Opus 세션에서도 테스트·공개 20건 실행처럼 출력이 긴 일은 `/check`·`/run-public`으로 돌린다(Sonnet이 처리해 Opus 토큰을 아낀다).
- 애매하면 Opus. 두 모델이 같은 결과를 낼 것이 분명한 반복 작업만 Sonnet.

## 작업 방식

- **개발 task는 [`docs/phases/`](docs/phases/README.md)가 단일 출처**(Jira는 일감 등록용). 착수는 `/task <ID>`, 현황은 `/tasks [담당자|단계]`. PR 제목은 `[P1-D02] …`, task 완료 처리는 그 PR 안에서 상태를 `완료`로 바꾼다.
- 브랜치 `feat|fix|chore|docs/<영역>-<id>-<주제>` (예: `feat/data-p1-d02-get-generation`). main 직접 push 금지, PR로만.
- 커밋 `type(영역): 요약` (예: `fix(data): 2025H1 단위 보정 경계일`). 영역 = contracts|data|ai|be|fe|infra|docs.
- 다른 영역 파일을 고치면 PR 본문에 적고 그 영역 담당 리뷰를 받는다(CODEOWNERS). `contracts/` 변경은 전원 공유.
- **완료 기준:** `make check` 통과. 채점 경로를 바꿨으면 공개 20건을 돌려 status 분포 변화를 PR에 적는다.
- 검증 결과는 통과 / 실패 / 미실행으로 나눠 보고한다. 돌리지 않은 검사를 통과로 적지 않는다.
- 실행 결과·로그·리포트는 커밋하지 않는다(`out/`, `reports/`는 gitignore). 필요하면 PR 본문이나 MinIO에 둔다.
- 공용 DB 쓰기, push, PR 병합은 지시받은 범위에서만 한다.
