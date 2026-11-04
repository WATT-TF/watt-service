# WATT? — 보령·신보령 태양광 근거형 질의응답 Agent

보령·신보령 태양광 설비의 일별 발전량·기상·SMP 데이터만 근거로, 현업 담당자의 자연어 질의에 **출처·수치·데이터 한계**를 밝혀 답하고 정해진 JSON 스키마(06)로 출력한다. 팀 WATT-TF · 에임위드 PoC.

- 수치 계산은 코드가 한다. LLM은 질의 해석(어떤 도구를 어떤 인자로 부를지)만 하고, 숫자를 만들지 않는다.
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
2. **모델 준비(Ollama)** — 채점용 모델은 `watt-mistral-lora:12b-q4km-ctx8192`(Mistral-Nemo 12B LoRA, GGUF Q4_K_M) 하나다. 아래 [모델 구성](#모델-구성) 참고.
   - 팀 노트북에는 이미 만들어져 있다. 확인: `ollama list`의 ID `2bc29880928a`, `ollama show watt-mistral-lora:12b-q4km-ctx8192 --modelfile`의 `FROM` blob 이름이 GGUF sha256과 같다.
   - 새로 만들 때: GGUF는 저장소에 없다(팀 HF 비공개 저장소에서 받는다, 절차는 DEC-20261102-02 "태그 재현"). 파일을 `ai/finetune/ollama/watt-mistral-lora-q4km.gguf`에 두고 지문을 확인한 뒤 만든다. 다시 만든 태그는 `ollama list` ID가 다르게 나올 수 있다. 같은 모델인지는 GGUF sha256으로 확인한다.

     ```bash
     sha256sum ai/finetune/ollama/watt-mistral-lora-q4km.gguf
     # 5414b41083f996467460e778c15c351de25f899f99e283d3b1f9b1c6beda7e57
     ollama create watt-mistral-lora:12b-q4km-ctx8192 -f ai/finetune/ollama/watt-mistral-lora.Modelfile
     ```
3. **LLM 접속정보** — 채점 코드는 **환경변수** `LLM_BASE_URL`·`LLM_MODEL`(필요하면 `LLM_API_KEY`·`LLM_TEMPERATURE`)·`LLM_TIMEOUT_S`(LLM 호출 제한 초, 비우면 60)만 읽고 `.env` 파일은 읽지 않는다. 채점용은 `LLM_COMPOSER_MODEL`을 **비워 둔다**(답 요약은 코드 템플릿).
   - 호스트에서 실행할 때: 아래 4번처럼 셸에 넘긴다
   - Docker로 실행할 때: `cp .env.example .env`(compose가 이 파일을 읽는다. `LLM_MODEL` 기본값이 채점용 모델이고, `LLM_BASE_URL`을 비우면 `http://host.docker.internal:11434/v1`)
   - `LLM_BASE_URL`·`LLM_MODEL`이 비어 있으면 LLM 없이 규칙 해석기로만 답한다. 출력 JSON의 `meta.model`이 `none`이면 이 경우다
4. **1문항 실행**

```bash
export LLM_BASE_URL=http://localhost:11434/v1 LLM_MODEL=watt-mistral-lora:12b-q4km-ctx8192 LLM_TEMPERATURE=0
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

## 모델 구성

근거: [DEC-20261103-02](docs/decisions/DEC-20261103-02-LLM-서술-대-템플릿-채택.md)(측정 표·선택 이유), [DEC-20261102-02](docs/decisions/DEC-20261102-02-비교-모델-선정.md)(최종 평가 모델·태그 재현). 도구 계획 모델과 서술 모델을 나누는 것은 멘토가 허용했다([DEC-20261027-02](docs/decisions/DEC-20261027-02-1차-멘토링-확인사항.md) #1).

| 용도 | 도구 계획 | 답 요약 | 설정 |
|---|---|---|---|
| **채점용**(`run_batch.py`) | `watt-mistral-lora:12b-q4km-ctx8192` | 코드 템플릿 | `LLM_MODEL`만 지정, `LLM_COMPOSER_MODEL` 비움 |
| **확장용**(시연·서비스) | `watt-mistral-lora:12b-q4km-ctx8192` | LLM 서술 `watt-gemma4-e2b-g20` | 시연 앱: `EXT_LLM_MODEL`·`EXT_LLM_COMPOSER_MODEL` |

- **확장용 서술 모델 만들기:** `gemma4:e2b`의 35층 중 20층만 GPU에 올린 태그다. 8GB GPU에서 도구 계획 모델과 함께 메모리에 올라가 문항마다 모델을 바꿔 싣지 않는다.

  ```bash
  ollama pull gemma4:e2b
  ollama create watt-gemma4-e2b-g20 -f ai/finetune/ollama/watt-gemma4-e2b-g20.Modelfile
  ```
- **서술은 숫자를 만들지 않는다.** 템플릿 요약의 결과 문장에서 수치·날짜·설비 ID를 가려 넘기고, 다시 쓴 문장이 검사(항목 이름·기호·주장 어휘·06 스키마·숫자 추적)를 하나라도 못 넘으면 템플릿 문장을 그대로 쓴다. 문항별 결과는 `logs/run.jsonl`의 `narration`(`llm` · `template:<사유>`)에 남는다.
- **확장용 서술 켜기:** `run_batch.py`·`make public`은 `LLM_COMPOSER_MODEL`, 시연 앱(`make up`·`make api`)은 `EXT_LLM_COMPOSER_MODEL`로 준다. 절차는 [확장용 모델 올리기](docs/guides/확장용_모델_올리기.md).
- 두 모델을 같은 GPU로 함께 쓰는 측정은 다른 Ollama 작업이 없을 때 한다. 다른 실행과 겹치면 응답시간이 크게 늘어난다.

### 채점 구성 선언

- **서빙:** 팀 노트북(RTX 4060 Laptop 8GB)의 Ollama 0.34.0, OpenAI 호환 주소 `http://localhost:11434/v1`. 채점 경로의 LLM 호출은 도구 계획 하나이고, 모델은 `watt-mistral-lora:12b-q4km-ctx8192`(Mistral-Nemo 12B LoRA, GGUF Q4_K_M, 컨텍스트 8192), temperature 0이다.
- **모델 지문:** GGUF sha256 `5414b41083f996467460e778c15c351de25f899f99e283d3b1f9b1c6beda7e57`. 받는 곳은 HF 비공개 저장소 `gbsa-watt/watt-p3a01`, 리비전 `8d5544b59933c1096b718d6527c675b9c0c2a731`, 파일 `p3a01-20261029-8affd65/gguf/watt-mistral-lora-q4km.gguf`이다. served-model-name·병합본 샤드 sha256은 vLLM 서빙에만 해당하는 항목이라 Ollama 경로에서는 GGUF sha256으로 대신한다.
- **연결이 끊겼을 때:** LLM이 연결 실패·타임아웃(`LLM_TIMEOUT_S`, 기본 60초, 문항 데드라인까지 남은 시간이 더 짧으면 그 시간)·잘못된 응답·빈 계획을 내면, 그 문항은 1회에 한해 규칙 해석기(예비 경로)로 답한다. 사유는 `logs/run.jsonl`의 `fallback_reason`(`connection` · `timeout` · `bad_response` · `empty_plan`)에 남는다. 접속정보를 비우면 처음부터 규칙 해석기로 답한다(`meta.model`=`none`).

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

시연 앱(확장 경로)을 새 PC에 처음부터 세우는 순서(DB 적재·리플레이·계정·보고서)는 [docs/guides/시연앱_새PC_설치.md](docs/guides/시연앱_새PC_설치.md).

작업 규칙은 [CLAUDE.md](CLAUDE.md)(사람·에이전트 공통), 담당자별 사용법은 [docs/guides/하네스_사용법.md](docs/guides/하네스_사용법.md), 지금 할 일은 [로드맵](docs/guides/로드맵.md), 결정 기록은 [docs/decisions/](docs/decisions/).
이전 저장소: [WATT-TF/WATT_SERVICE](https://github.com/WATT-TF/WATT_SERVICE) (2026-10-27 이전 이력).
