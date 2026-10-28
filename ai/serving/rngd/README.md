# RNGD(NPU) 서빙 — 확장 경로 `EXT_LLM_*`

furiosa-llm의 OpenAI 호환 엔드포인트를 **확장 경로**(`EXT_LLM_*`)에 연결한다.
채점 경로(`LLM_*`)는 GPU(Ollama) 그대로 두고, 이 폴더의 어떤 것도 채점 경로에서 쓰지 않는다.
주소·모델·키는 `.env`에만 둔다. 이 문서와 코드에는 실제 값을 쓰지 않는다.

측정 결과(비교표)는 이 저장소에 커밋하지 않는다. PR 본문과 결정로그(DEC)에 붙인다.

## 0. 서버 환경 확인

설치는 하지 않는다. 서버에 이미 깔린 SDK/펌웨어(2026.4.0)와 장치(RNGD 4장, `npu4`~`npu7`)를 확인만 한다.

```bash
furiosa-llm version            # 2026.4.0 계열인지 (서브커맨드다. --version은 오류)
furiosa-smi info               # npu4~npu7 4장, 펌웨어 버전, 전력(W) 열이 보이는지
furiosa-llm serve --help       # 아래 옵션 이름(--devices, --tool-call-parser 등)이 이 버전에 있는지
```

`furiosa-smi info` 출력에서 전력 열의 형식(예: `40.0 W`)을 확인해 둔다. `bench.py`는 출력의 `<숫자> W`를 더한다.
다른 장치(다른 사람이 쓰는 NPU)가 같은 출력에 나오면 `BENCH_POWER_MATCH`로 줄을 거른다(3절).

서버에 직접 만든 계정을 쓰면 홈 폴더 소유권(`chown`)과 NPU 장치 그룹 권한을 먼저 확인한다.

## 1. 모델 단계

작은 모델부터 올리며 단계마다 `llm_check`와 `bench.py`를 돌린다. 모델은 RNGD용으로 컴파일된 FP8 아티팩트를 쓴다.

| 단계 | 모델(`/v1/models` id) | NPU | `--tool-call-parser` | `--reasoning-parser` | 비고 |
|---|---|---|---|---|---|
| 1 | `furiosa-ai/Qwen3-8B-FP8` | 1장 (`npu:4`) | `hermes` | `qwen3` | thinking 끄기 필요 |
| 2 | `furiosa-ai/Qwen3-8B-FP8` 데이터 병렬 | 4장 (`npu:4`~`npu:7`), `-dp 4` | `hermes` | `qwen3` | 동시 처리량 비교용 |
| 3 | `furiosa-ai/Qwen3-32B-FP8` (EXAONE-4.0-32B-FP8은 선택) | 4장, 텐서 병렬 고정 | Qwen3: `hermes` / EXAONE: `serve --help`·모델 카드로 확인 | Qwen3: `qwen3` / EXAONE: `exaone4` | 32B급 |
| 4 | `furiosa-ai/Llama-3.3-70B-Instruct-FP8-dynamic` | 4장, 텐서 병렬 고정 | `llama3_json` | 주지 않음(추론 모델 아님) | 최대 모델 |

실행 형태(옵션 이름은 0단계 `--help` 결과에 맞춘다). Qwen3 예:

```bash
furiosa-llm serve <모델 아티팩트> \
  --devices "npu:4" \
  --host 127.0.0.1 --port <포트> \
  --enable-auto-tool-choice --tool-call-parser hermes \
  --reasoning-parser qwen3 \
  --default-chat-template-kwargs '{"enable_thinking": false}'
```

- **공용 서버는 `--host 127.0.0.1`로 띄운다.** 외부에 포트를 열지 않고, 접속은 SSH 터널로만 한다(2절).
- **`--reasoning-parser`를 꼭 준다**(Qwen3 `qwen3`, EXAONE 4.0 `exaone4`). 안 주면 `<think>…</think>`가 `content`에 섞여 나온다(1단계에서 확인).
- **32B·70B는 미리 컴파일된 아티팩트(FXB)가 4장 텐서 병렬로 고정**돼 있다. 4장을 다 쓰므로 다른 모델과 장을 나눠 쓸 수 없다.
  서버 시작 직후 사전 프로파일링 동안은 전력이 높게 나오니, `furiosa-smi info`에서 장당 ~40W로 떨어진 뒤 측정한다.

- **4장 사용**: `--devices "npu:4,npu:5,npu:6,npu:7"`. 2단계(8B 데이터 병렬)는 `-dp 4`로 한 주소에 띄운다.
- **데이터 병렬 라우팅** `--data-parallel-routing-policy`: 기본값 `scoring`은 프리픽스 캐시 지역성을 우선해,
  비슷한 프롬프트를 반복하는 벤치마크에서는 요청이 한 장에 쏠린다(2단계에서 4장 중 1장만 부하 확인).
  **처리량 측정은 `round-robin`으로** 한다. 측정 중에는 다른 창에서 `watch -n1 furiosa-smi info`로 장별 전력을 보고
  부하가 실제로 나뉘는지 확인한다.
- **Qwen3 thinking 끄기**: 서버에서 `--default-chat-template-kwargs '{"enable_thinking": false}'`로 기본값을 끄거나,
  요청마다 본문에 `"chat_template_kwargs": {"enable_thinking": false}`를 넣는다. 벤치마크는 `BENCH_EXTRA_BODY`로 넣는다(아래 3절).
  서버 옵션 방식은 아직 검증 전이다(측정은 요청마다 껐음). 이 옵션으로 띄운 뒤 `make llm-check`에서 `thinking 0자`가 나오는지 확인한다.
  끄지 않으면 TTFT·토큰 수에 thinking이 섞여 GPU와 비교가 안 된다.
- **모델 캐시**: 공용 서버에는 모델이 `/root/.cache/huggingface`에 미리 받아져 있을 수 있다.
  단 furiosa-ai 모델은 기본 revision이 release 태그라, 캐시에 그 ref가 없으면 `HF_HUB_OFFLINE=1` 로드가
  `LocalEntryNotFoundError`로 실패한다(실제 확인). 아래 "70B 띄우기" 방법으로 계정 전용 캐시에 온라인으로 받는다.

**70B 띄우기(실제 사용한 방법).** 계정 홈 디스크(125GB, 여유 61GB)는 70B(약 70GB)에 부족했다.
그래서 3.5TB 공용 디스크(`/root/.cache`)에 계정 전용 캐시를 만들어 온라인으로 받는다.

```bash
# (root로 한 번) 계정 전용 캐시 폴더
mkdir -p /root/.cache/<계정>-hf && chown <계정>:<계정> /root/.cache/<계정>-hf && chmod o+x /root/.cache

# (계정, tmux 안에서) 다운로드가 길어 노트북 연결이 끊겨도 계속되게 tmux를 쓴다
tmux new -s llm
unset HF_HUB_OFFLINE
export HF_HOME=/root/.cache/<계정>-hf      # 이 쉘에서만 유효하다. 새 쉘이면 다시 export
furiosa-llm serve furiosa-ai/Llama-3.3-70B-Instruct-FP8-dynamic \
  --devices "npu:4,npu:5,npu:6,npu:7" \
  --host 127.0.0.1 --port 8000 \
  --enable-auto-tool-choice --tool-call-parser llama3_json
```
- 서버는 원격이므로 접속은 SSH 터널로 한다(DEC-20261028-01, 2절).

## 2. 확장 경로 연결과 `llm_check`

**SSH 터널(노트북에서 실행).** `make llm-check`는 컨테이너 안에서 `host.docker.internal`로 접속하므로,
터널은 컨테이너에서 닿되 LAN에는 열리지 않는 주소에 연다. 로컬 8000은 api가 쓰므로 8001을 쓴다.

```bash
ssh -N -o ExitOnForwardFailure=yes -L <바인드 주소>:8001:localhost:<serve 포트> -p <SSH 포트> <계정>@<서버>
```

| 환경 | `<바인드 주소>` | 이유 |
|---|---|---|
| 맥 (Docker Desktop) | `127.0.0.1` | Docker Desktop은 루프백으로 열어도 `host.docker.internal`이 닿는다 |
| WSL·리눅스 (docker 엔진) | docker0 주소, 기본 `172.17.0.1` (`ip -4 addr show docker0`로 확인) | compose의 `host-gateway`가 이 주소로 풀린다 |

> 주의: **`0.0.0.0`에 열지 않는다.** furiosa-llm은 키 없이 뜨므로, 맥에서는 LAN·공용 와이파이에 그대로 열리고
> WSL2 mirrored 모드도 LAN에 열린다. LAN에 여는 것은 SSH 하나뿐이라는 원칙을 따른다(DEC-20261028-01). 측정이 끝나면 터널을 끈다.

`.env`에 확장 경로만 넣는다(`LLM_*`는 바꾸지 않는다).

```bash
EXT_LLM_BASE_URL=http://host.docker.internal:8001/v1
EXT_LLM_MODEL=<serve가 /v1/models에 내는 id 그대로>   # 예: furiosa-ai/Qwen3-8B-FP8
EXT_LLM_REASONING_EFFORT=        # 비워 둔다
EXT_LLM_API_KEY=                 # 서버에 키가 없으면 비워 둔다. 비우면 키를 보내지 않는다(LLM_API_KEY를 물려받지 않음)
```

```bash
make llm-check
```

- `models @ <주소> [OpenAI 호환(Ollama 아님)]: <모델 id>`가 나오고 `[확장 EXT_LLM_MODEL] … reasoning_effort=보내지 않음`이면 연결된 것이다.
- `reasoning_effort`는 Ollama 서버에만 보낸다(주소 루트의 `/api/version` 응답으로 판별). RNGD에는 채점값(`none`)을 물려받아도 보내지 않는다.
- 출력(주소는 가림)을 PR 본문 "llm_check 연결 기록"에 붙인다.

## 3. 측정 방법 (`bench.py`)

GPU·NPU를 **같은 스크립트·같은 설정**으로 재고, 대상만 환경변수로 바꾼다. 전력 명령은 가속기가 있는 호스트에서만 읽히므로
NPU 측정은 **RNGD 서버에서** 실행한다(GPU는 GPU 호스트에서). 표준 라이브러리만 써서 `python3`만 있으면 된다.

서버로 폴더 복사(최신 scp는 SFTP라 `:~/경로`의 `~`를 못 풀어 실패한다. 홈 상대경로 `:rngd`를 쓴다):

```bash
scp -P <SSH 포트> -r ai/serving/rngd <계정>@<서버>:rngd
```

`BENCH_POWER_MATCH`는 쓰는 장수에 맞춘다: 1장이면 `'npu4'`, 4장부터 `'npu[4-7]'`.

| 변수 | 뜻 |
|---|---|
| `BENCH_BASE_URL`·`BENCH_MODEL` | 대상(비우면 `EXT_LLM_*`) |
| `BENCH_API_KEY` | 키(비우면 `EXT_LLM_API_KEY`. 채점 키 `LLM_API_KEY`는 쓰지 않는다) |
| `BENCH_LABEL` | 결과 이름. 표의 "대상" 열 (예: `gpu-ollama-8b`, `npu-qwen3-8b-1`) |
| `BENCH_DEVICE` | `npu`(furiosa-smi) · `gpu`(nvidia-smi) · `none` |
| `BENCH_POWER_CMD`·`BENCH_POWER_MATCH` | 전력 명령 직접 지정 · 더할 줄 정규식(선택) |
| `BENCH_EXTRA_BODY` | 요청 본문에 덧붙일 JSON (thinking 끄기 등) |

```bash
# NPU 1장 (서버에서, Qwen3 thinking 끔)
BENCH_BASE_URL=http://localhost:<serve 포트>/v1 BENCH_MODEL=furiosa-ai/Qwen3-8B-FP8 \
BENCH_LABEL=npu-qwen3-8b-1 BENCH_DEVICE=npu BENCH_POWER_MATCH='npu4' \
BENCH_EXTRA_BODY='{"chat_template_kwargs":{"enable_thinking":false}}' \
  python3 rngd/bench.py --concurrency 1,4,8,16 --out rngd/out

# GPU (Ollama, 같은 계열 모델로 thinking 끔)
BENCH_BASE_URL=<Ollama 주소>/v1 BENCH_MODEL=<모델> BENCH_LABEL=gpu-ollama-8b BENCH_DEVICE=gpu \
BENCH_EXTRA_BODY='{"reasoning_effort":"none"}' \
  python3 ai/serving/rngd/bench.py --concurrency 1,4,8,16

# 비교표(마크다운) → PR 본문·DEC에 붙인다 (서버 결과 JSON은 out/bench로 가져와 함께 묶는다)
python3 ai/serving/rngd/bench.py --summary
```

측정 항목(동시 요청 수준마다):

- **TTFT p50·p95**: 요청 시작 → 첫 출력 토큰(스트리밍).
- **토큰/초(요청)**: 첫 토큰 이후 디코딩 속도의 중앙값.
- **처리량**: 수준 전체 출력 토큰 ÷ 벽시계 시간, 요청/초. 출력 토큰은 서버 `usage`, 없으면 스트림 청크 수.
- **전력**: 측정 구간 1초 간격 평균·최대 W, 시작 전 유휴 W, 토큰/J(처리량 ÷ 평균 W).
- **도구 호출 1건**: 합성 도구 1개로 `tool_calls` 이름·필수 인자가 맞는지(성공/실패와 응답 시간).
  실패하면 `--tool-call-parser`를 먼저 의심한다.

고정 조건: `--max-tokens 256`, `temperature 0`, 워밍업 2회(적재·컴파일 시간 제외), 수준별 요청 수 `max(8, 2×동시)`.
프롬프트는 일반 서술형 합성 문장이다(공개 질문 원문 아님). 조건을 바꾸면 비교표에 적는다.

**고동시성 주의**: `bench.py` 한 프로세스(스레드 기반)는 동시 64 수준에서 클라이언트 자체가 병목이 될 수 있다.
필요하면 `BENCH_LABEL`만 바꾼 프로세스 여러 개로 동시 수를 나눠 같은 시각에 시작하고 처리량을 합산한다.
시작 시각이 완전히 겹치지 않으면 합계는 상한값이므로 그렇게 적는다. 전력은 프로세스 하나에서만 재거나 `BENCH_DEVICE=none`으로 끈다.
결과는 `out/bench/<label>-<시각>.json`(gitignore)에 쌓인다.

## 4. 파인튜닝 병합 모델 → `fxb build` → 서빙 → `EXT_LLM_*` → `llm_check`

도구 계획 LoRA를 병합한 bf16 모델(`ai/finetune/merge.py` 출력, `ai/finetune/README.md` 2절)을 RNGD에 올리는 순서다.
채점 경로(`LLM_*`)는 그대로 두고 확장 경로로만 연결한다. 병합 모델·FXB는 커밋하지 않는다(HF private·MinIO).

**4-1. 입력 확인(서버로 옮기기 전).** 병합 폴더에 safetensors 샤드, `merge_manifest.json`(샤드 해시), 토크나이저·`chat_template`이 있어야 한다.
서버에서 받은 뒤 `merge_manifest.json`의 해시와 대조한다.

```bash
sha256sum <병합 폴더>/*.safetensors          # merge_manifest.json의 shards와 같아야 한다
```

**4-2. 컴파일(`fxb build`).** 옵션 이름은 0절처럼 서버의 `--help`로 먼저 확인한다(이 절의 명령 형태는 아직 서버에서 검증 전이다).

```bash
fxb build --help                              # 입력 형식(HF 폴더)·정밀도·병렬(--devices/tp) 옵션 이름 확인
fxb build <병합 폴더> -o <FXB 출력 폴더> <확인한 정밀도·병렬 옵션>
```

- 정밀도: bf16 병합본을 그대로 컴파일하는지, FP8 양자화 단계가 따로 필요한지 SDK 문서로 확인한다.
  **베이스와 같은 경로·같은 정밀도로 컴파일한 FXB끼리 비교한다**(1절의 `furiosa-ai/Qwen3-8B-FP8`은 미리 만든 FP8 아티팩트라
  파인튜닝 전후 비교 기준으로 쓰면 정밀도 차이가 섞인다 → 베이스 `Qwen/Qwen3-8B`도 같은 명령으로 컴파일해 기준선으로 쓴다).
- 컴파일 시간·사용 장수·FXB 크기를 기록한다(PR 본문).

**4-3. 학습 설정과 서빙 설정 일치 확인.** 학습 데이터의 렌더링 설정은 `out/finetune/summary.json`의 `render`에 있다.

```bash
python3 -c "import json; print(json.load(open('out/finetune/summary.json'))['render'])"
# 예: {'format': 'qwen3_chat_template_tools', 'thinking': False, 'prompt_version': 'plan_v0'}
```

| 학습 설정 | 서빙 옵션(1절 형식) | 맞지 않으면 |
|---|---|---|
| 정답 형식 `<tool_call>{"name","arguments"}</tool_call>`(hermes) | `--enable-auto-tool-choice --tool-call-parser hermes` | 호출이 `tool_calls`가 아니라 본문에 남는다(평가 strict 실패) |
| `thinking: false` | `--reasoning-parser qwen3` + `--default-chat-template-kwargs '{"enable_thinking": false}'` | 빈 `<think>` 블록 위치가 학습과 달라 정확도가 떨어질 수 있다 |
| `thinking: true` | `--reasoning-parser qwen3`, 기본 템플릿 옵션(끄지 않음) | 위와 같음 |
| `prompt_version` | 평가·서빙 쪽 system 프롬프트도 같은 버전(`watt_ai.core.prompts`) | 학습하지 않은 프롬프트로 평가하게 된다 |

```bash
furiosa-llm serve <FXB 출력 폴더> --devices "npu:4" --host 127.0.0.1 --port <포트> \
  --enable-auto-tool-choice --tool-call-parser hermes \
  --reasoning-parser qwen3 --default-chat-template-kwargs '{"enable_thinking": false}'
```

**4-4. 확장 경로 연결과 `llm_check`.** 2절과 같다(SSH 터널 → `.env`의 `EXT_LLM_*`만 바꿈).

```bash
EXT_LLM_BASE_URL=http://host.docker.internal:8001/v1
EXT_LLM_MODEL=<serve가 /v1/models에 내는 id 그대로>
make llm-check                                # models에 새 모델 id, thinking 0자, 도구 호출 성공이면 연결된 것
```

**4-5. 일치 확인 마무리(짧은 평가).** 같은 설정으로 몇 문항만 돌려 서버 파서가 호출을 `tool_calls`로 내는지 본다.

```bash
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune --label rngd-lora-smoke --limit 20 \
  --out out/plan_accuracy/rngd_lora_smoke.json
```

- 출력의 `parse_sources`에 `content`가 0이고 strict·lenient 값이 같아야 한다. `content`가 있으면 `--tool-call-parser`를,
  응답에 `<think>` 내용이 섞이면 `--reasoning-parser`·`enable_thinking`을 먼저 의심한다.
- 확인되면 전체 평가(합성 홀드아웃 + 공개 질문)를 돌리고 GPU 결과와 `compare`로 묶는다(`ai/finetune/RUNBOOK.md` 4단계).
