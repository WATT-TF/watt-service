# WATT? — 보령·신보령 태양광 근거형 질의응답 Agent

보령·신보령 태양광 설비의 일별 발전량·기상·SMP 데이터만 근거로, 현업 담당자의 자연어 질의에 **출처·수치·데이터 한계**를 밝혀 답하고 정해진 JSON 스키마(06)로 출력한다. 팀 WATT-TF · 에임위드 PoC.

- 수치 계산은 코드가 하고 LLM은 서술만 한다.
- 데이터에 없는 수치는 만들지 않는다(`partial`·`refused`).
- 모든 답은 스키마 검증을 통과해야 출력된다.

## 평가자 실행 방법

필요: Git, [uv](https://docs.astral.sh/uv/). Python 3.12는 uv가 맞춰 준다.

```bash
git clone https://github.com/WATT-TF/watt-service.git
cd watt-service
uv sync
```

1. **제공 데이터 배치** — 「교육생 PoC용 자료」의 파일을 `data/provided/`에 그대로 복사한다(또는 `WATT_DATA_DIR`에 그 폴더 경로 지정). 확인: `uv run python -m watt_data.paths --verify`
2. **LLM 접속정보** — 기준 모델은 Ollama `gemma4:e4b`다(`ollama pull gemma4:e4b`, 근거 [DEC-20261027-03 #2](docs/decisions/DEC-20261027-03-P1-질의해석-LLM-도구호출.md)). 채점 코드는 **환경변수** `LLM_BASE_URL`·`LLM_MODEL`(필요하면 `LLM_API_KEY`·`LLM_TEMPERATURE`)만 읽고 `.env` 파일은 읽지 않는다.
   - 호스트에서 실행할 때: 아래처럼 셸에 넘긴다
   - Docker로 실행할 때: `cp .env.example .env`(compose가 이 파일을 읽는다. `LLM_BASE_URL`을 비우면 `http://host.docker.internal:11434/v1`)
   - `LLM_BASE_URL`·`LLM_MODEL`이 비어 있으면 LLM 없이 규칙 해석기로만 답한다. 출력 JSON의 `meta.model`이 `none`이면 이 경우다
3. **1문항 실행**

```bash
export LLM_BASE_URL=http://localhost:11434/v1 LLM_MODEL=gemma4:e4b
uv run python run_batch.py --input <질문 1건.jsonl> --output <출력 폴더>
```

입력은 `{"query_id": "...", "question": "..."}` 한 줄. 출력 폴더에 `<query_id>.json`이 생긴다. 오류는 0이 아닌 종료 코드와 stderr의 JSON 한 줄로 알린다.

**Docker로 실행 (DB 없음)** — 입력·출력 폴더를 컨테이너에 붙인다(`-v`). 제공 데이터는 compose가 `data/provided/`(또는 `.env`의 `WATT_DATA_HOST_DIR`)를 붙인다.

```bash
mkdir -p in out && cp <질문 1건.jsonl> in/q.jsonl
docker compose build agent
docker compose run --rm --user "$(id -u):$(id -g)" -v "$PWD/in:/app/in:ro" -v "$PWD/out:/app/out" agent python run_batch.py --input /app/in/q.jsonl --output /app/out
```

`make compose-one`(공개 질문 N번째 줄, `N=1` 기본)도 같은 방식으로 1건을 돌린다.

## 저장소 구조

| 폴더 | 내용 |
|---|---|
| `contracts/` | 영역 간 계약: 06 답변 스키마, 공용 코드표, API 스키마 |
| `data/` | 제공 데이터 로더·조회/계산 함수·근거표·알림·ETL·DB 스키마 |
| `ai/` | `core` 채점 경로(질의 해석·답 생성·검증), `ext` 확장(RAG 등), `eval` 평가 도구 |
| `be/` | FastAPI 백엔드 |
| `fe/` | React 프런트엔드 |
| `infra/` | DB 초기화, 점검 스크립트, 영역 경계·위생 검사 |
| `docs/` | 결정로그(`decisions/`), 안내(`guides/`) |

각 영역은 독립 패키지(uv workspace)이고 의존 방향은 `contracts ← data ← ai ← be`로 고정돼 있다(`infra/checks/`가 검사).

## 개발

```bash
uv sync --all-packages     # 전체 개발 환경
make check                 # 경계·위생 검사 + ruff + pytest (PR 전 필수)
make public                # 공개 20건 일괄 실행 → out/
make api                   # 백엔드 개발 서버 (FastAPI, :8000)
make web                   # 화면 개발 서버 (Vite, :5173, /api → :8000) — 먼저 npm --prefix fe install
make up                    # 확장 경로 전체(docker): api·web·postgres·minio
```

작업 규칙은 [CLAUDE.md](CLAUDE.md)(사람·에이전트 공통), 담당자별 사용법은 [docs/guides/하네스_사용법.md](docs/guides/하네스_사용법.md), 지금 할 일은 [로드맵](docs/guides/로드맵.md), 결정 기록은 [docs/decisions/](docs/decisions/).
이전 저장소: [WATT-TF/WATT_SERVICE](https://github.com/WATT-TF/WATT_SERVICE) (2026-10-27 이전 이력).
