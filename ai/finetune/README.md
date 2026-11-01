# 도구 계획 LoRA 파인튜닝 (확장 경로)

학습 데이터·어댑터·병합 모델·FXB는 커밋하지 않는다(`out/`, MinIO·HF private).

## 인프라 구성 — GPU에서 학습, NPU에서 서빙

채점 경로(`run_batch.py`, 노트북 Ollama, `LLM_*`)는 그대로 두고, RunPod GPU와 RNGD는 확장 경로(`EXT_LLM_*`)에만 쓴다.
전체 실행 순서와 명령은 [RUNBOOK.md](RUNBOOK.md), RNGD 컴파일·서빙 절차는 [`ai/serving/rngd/README.md` 4절](../serving/rngd/README.md#4-파인튜닝-병합-모델--fp8--fxb-build--서빙--ext_llm_--llm_check)을 따른다.

| 환경 | 역할 | 경로 |
|---|---|---|
| 노트북 (RTX 4060 8GB, Ollama) | 채점 실행, 개발, 합성 데이터 생성 | 채점 + 개발 |
| RunPod GPU (H100, vLLM) | LoRA 학습, 병합, FP8 변환, 품질 기준 평가 | 확장 (학습) |
| RunPod RNGD (NPU) | FP8 모델 컴파일(`fxb build`)·서빙·성능 측정 | 확장 (서빙) |
| HF private (또는 MinIO) | 어댑터, 병합본, FP8 모델, 평가 결과 보관 | 공통 저장소 |

```mermaid
flowchart LR
    subgraph LAPTOP["노트북 · WSL2 · RTX 4060 8GB"]
        REPO["watt-service 레포"]
        SYN["합성 데이터 생성기<br/>+ 누출 검사"]
        subgraph SCORE["채점 경로 (변경 없음)"]
            BATCH["run_batch.py"]
            OLLAMA["Ollama<br/>LLM_*"]
        end
        subgraph EXT["확장 경로 · compose app"]
            API["FastAPI · worker"]
            FE["React · nginx"]
        end
    end

    subgraph GPU["RunPod GPU Pod · H100 · vLLM"]
        TRAIN["LoRA 학습<br/>bf16"]
        MERGE["병합 → FP8 변환"]
        GEVAL["plan_accuracy<br/>품질 기준 평가"]
    end

    subgraph STORE["HF private / MinIO"]
        ART["어댑터 · 병합본<br/>FP8 모델 · run JSON"]
    end

    subgraph NPU["RunPod RNGD Pod · Furiosa"]
        BUILD["fxb build"]
        SERVE["furiosa-llm serve<br/>OpenAI 호환 API"]
        NEVAL["plan_accuracy<br/>성능·정확도 평가"]
    end

    BATCH --> OLLAMA
    REPO --> SYN
    SYN -- "train/eval.jsonl" --> TRAIN
    TRAIN --> MERGE --> GEVAL
    MERGE -- "업로드" --> ART
    ART -- "다운로드" --> BUILD
    BUILD --> SERVE --> NEVAL
    API -- "EXT_LLM_* · SSH 터널" --> SERVE
    FE --> API
```

### 모델 파이프라인

각 평가 라벨(`base-bf16-gpu` 등)은 `plan_accuracy run --label` 값이다. 관문 4-A의 실행 방법은 [RUNBOOK.md](RUNBOOK.md) 4단계.

```mermaid
flowchart TD
    BASE["베이스 모델<br/>Qwen3-8B · 비중국 후보"]

    subgraph G["RunPod GPU"]
        B0["베이스 평가<br/>base-bf16-gpu"]
        L1["LoRA 학습 · 1 epoch"]
        M1["병합 · bf16"]
        E1["평가<br/>lora-bf16-gpu"]
        Q1["FP8 변환"]
        E2["평가<br/>lora-fp8-gpu"]
    end

    subgraph N["RNGD NPU"]
        GATE{"관문 4-A<br/>공식 FP8 vs base_fp8<br/>차이 1%p 이내?"}
        C1["fxb build"]
        S1["서빙 · 평가<br/>lora-fp8-rngd"]
        STOP["RNGD 비교 보류<br/>원인 분석"]
    end

    TABLE["비교표<br/>품질표 · 성능표"]

    BASE --> B0 --> L1 --> M1 --> E1 --> Q1 --> E2
    Q1 --> GATE
    GATE -- "통과" --> C1 --> S1
    GATE -- "실패" --> STOP
    B0 --> TABLE
    E1 --> TABLE
    E2 --> TABLE
    S1 --> TABLE
```

### 비교표 설계

```mermaid
flowchart LR
    subgraph Q["품질표 · 어떤 모델이 잘하나"]
        Q1["모델별 strict 정확도<br/>RunPod GPU bf16 기준"]
        Q2["파인튜닝 효과<br/>base → lora"]
        Q3["양자화 손실<br/>bf16 → fp8"]
    end
    subgraph P["성능표 · 어디서 돌리나"]
        P1["노트북 Ollama<br/>현장 배포 가능성"]
        P2["RunPod GPU<br/>클라우드 기준값"]
        P3["RNGD NPU<br/>지연·처리량·비용"]
    end
    Q --> D["모델 선택"]
    P --> O["운영 환경 선택"]
```

- GPU bf16 → GPU fp8 차이는 **양자화 손실**, GPU fp8 → RNGD fp8 차이는 **NPU 차이**로 본다.
- 품질 비교는 RunPod GPU bf16을 기준점으로 삼고, 성능 비교는 같은 모델을 환경별로 잰다.
- 최종 비교표의 열(라벨)과 관문 결과 첨부 방식은 [RUNBOOK.md](RUNBOOK.md) 5단계.

## 0. 합성 데이터 (로컬)

```bash
uv run python -m watt_ai.ext.finetune --out out/finetune      # summary.json의 leakage.passed가 true여야 학습 스크립트가 진행한다
```

- system 프롬프트는 `watt_ai.core.prompts.plan_prompt`(서빙과 같은 함수). 버전은 `summary.json`의 `render.prompt_version`.
  계획 프롬프트 버전이 바뀌면 다시 생성만 하면 된다.
- thinking은 기본 꺼짐(서빙 `enable_thinking: false`와 같음). 서빙을 켜고 쓸 때만 `--thinking`으로 생성한다.
- `summary.json`의 `feature_coverage`: 홀드아웃 템플릿의 호출 모양(도구·인자 이름)과 템플릿 `feature`가 학습에 1건 이상 있는지.
  `uncovered`에 남은 템플릿은 평가가 문구 일반화가 아니라 처음 보는 기능을 잰다. 채울 때는 홀드아웃 템플릿을 바꾸지 말고
  다른 문구의 학습 전용 템플릿(`@template(..., train_only=True, feature=...)`)을 더한다(홀드아웃 선택·평가 샘플이 바뀌지 않는다).

## 1. 학습 (GPU Pod, bf16 LoRA)

```bash
uv pip install -r ai/finetune/requirements.txt --extra-index-url https://download.pytorch.org/whl/cu132 --extra-index-url https://download.pytorch.org/whl/cu130 --index-strategy unsafe-best-match   # 빈 venv, torch·torchvision 고정 짝
python ai/finetune/train_lora.py --data out/finetune --base Qwen/Qwen3-8B --revision <커밋> --out out/lora --check-only
python ai/finetune/train_lora.py --data out/finetune --base Qwen/Qwen3-8B --revision <커밋> --out out/lora
```

`--check-only`가 먼저 확인하는 것(`out/lora/preflight.json`):
- **템플릿 일치**: 생성기가 렌더링한 문자열 = `tokenizer.apply_chat_template(messages, tools, enable_thinking)`.
  어긋나면 학습하지 않는다(서빙 hermes 파서·채팅 템플릿과 다른 형식을 학습하게 되므로).
- **토큰 길이 실측**: 이 Pod 토크나이저로 전 샘플의 prompt·completion 토큰을 세고, 잘리는 샘플이 없게
  `max_seq_length`를 정한다(최대 + 32를 64 배수로 올림). `--max-seq-length`를 주면 가장 긴 샘플보다 짧을 때 멈춘다.

학습 시작 직전에 **프롬프트 마스킹**을 실제 배치로 확인한다: 라벨이 살아 있는 위치 = completion 토큰 위치(손실은 assistant 응답에만).
메모리: 8B bf16 + LoRA + gradient checkpointing 기준 40GB 이상 GPU 권장.

## 2. 병합 (bf16 → safetensors)

```bash
python ai/finetune/merge.py --base Qwen/Qwen3-8B --revision <커밋> --adapter out/lora/adapter --out out/merged
```

bf16 베이스에 병합하고 모든 가중치 bf16·LoRA 키 없음을 확인한 뒤 safetensors(+토크나이저·채팅 템플릿)로 저장한다.
RNGD `fxb build` 레지스트리에는 Qwen3-8B가 FP8로만 있어서, 이 폴더를 공식 `Qwen/Qwen3-8B-FP8` 형식으로 양자화해 빌드 입력으로 쓴다:

```bash
python ai/finetune/quantize_fp8.py quantize --source out/merged --reference <공식 Qwen3-8B-FP8 폴더 또는 HF id> --out out/merged_fp8 --device cuda
python ai/finetune/quantize_fp8.py verify --candidate <베이스를 양자화한 폴더> --reference <공식 FP8 폴더> --original <베이스 BF16 폴더>
```

목표 형식(FP8로 바꿀 텐서, 스케일 이름·dtype·shape, `quantization_config`)은 기준 모델의 config·safetensors 헤더에서 읽는다(`fp8_spec.py`).
이후 RNGD 컴파일·서빙은 위 [인프라 구성](#인프라-구성--gpu에서-학습-npu에서-서빙) 절의 링크를 따른다.

## 3. 도구 계획 정확도 평가 (파인튜닝 전후·모델 비교)

같은 코드로 OpenAI 호환 엔드포인트면 어디든 잰다(Ollama·GPU vLLM·RNGD furiosa-llm). 접속정보는 `EXT_LLM_*`(`.env`)로만 넘긴다.
평가 세트: 합성 홀드아웃(`out/finetune/eval.jsonl`, 정답 호출 있음)과 공개 질문(평가 전용, 정답 호출 없음 → 스키마 유효·거부·응답시간만).

**Pod에서 베이스 Qwen3-8B부터** (vLLM, 학습 데이터와 같은 hermes 파서·thinking 꺼짐):

```bash
vllm serve Qwen/Qwen3-8B --revision <커밋> --host 127.0.0.1 --port 8000 \
  --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3
export EXT_LLM_BASE_URL=http://127.0.0.1:8000/v1 EXT_LLM_MODEL=Qwen/Qwen3-8B EXT_LLM_TEMPERATURE=0

uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune --label base-bf16-gpu --out out/plan_accuracy/base_bf16_gpu_synthetic.json
uv run python -m watt_ai.eval.plan_accuracy run --dataset public    --data out/finetune --label base-bf16-gpu --out out/plan_accuracy/base_bf16_gpu_public.json
```

파인튜닝 후의 비교 경로(BF16·FP8, GPU·RNGD, 관문)는 위 [인프라 구성](#인프라-구성--gpu에서-학습-npu에서-서빙) 절, 실행 명령은 [RUNBOOK.md](RUNBOOK.md) 3~5단계.
RNGD: [`ai/serving/rngd/README.md`](../serving/rngd/README.md)대로 띄우고 `EXT_LLM_BASE_URL`·`EXT_LLM_MODEL`만 바꾼다(코드 변경 없음).
Ollama: `EXT_LLM_BASE_URL=http://<호스트>:11434/v1`. thinking 끄는 옵션은 서버마다 달라 `EXT_LLM_EXTRA_BODY`로 넘긴다.

비교표:

```bash
uv run python -m watt_ai.eval.plan_accuracy compare out/plan_accuracy/*.json --out out/plan_accuracy/compare.md
```

- 요청 본문에 `chat_template_kwargs.enable_thinking`을 생성 데이터의 thinking 값으로 넣는다(모르는 서버는 무시).
- 한 run JSON에 모델·엔드포인트(키·쿼리 제거)·temperature·프롬프트 버전·데이터 시드·정규화 규칙(`norm_v1`)·지표·문항별 결과가 남는다.
  같은 커밋·같은 데이터(`summary.json`)로 모델만 바꿔 비교한다. 결과 파일은 커밋하지 않는다(PR 본문·DEC에 표만 붙인다).
- `--limit N`으로 먼저 몇 문항만 돌려 접속·파서를 확인한다(`parse_sources.content`가 0이 아니면 서버 tool-call 파서 설정 문제).
- 정답은 학습 목표 호출(`tool_calls`) 하나와, 같은 답을 얻는 다른 타당한 계획(`meta.also_accept`, 예: 설비 하나를 물을 때
  그 설비 본부로 좁힌 `list_facilities`) 중 어느 것이든 인정한다. 학습 데이터에는 `tool_calls`만 들어간다.
  도구를 부르지 않고 답하면 설비표로 답할 수 있는 질문이어도 오답이다(근거가 도구 실행 결과여야 한다). `summary.json`의 `answer_policy`.
- `examples <run> --tool <도구>`: 그 도구의 불일치 문항(정답·예측 예시, 예측 인자 모양별 건수).
  `rescore <run> [--relabel]`: 모델을 다시 부르지 않고 지금 규칙·정답으로 다시 채점한다(결과에 `rescored` 출처가 남는다).
- 비교표 끝에 오류 분석(strict): 혼동표(정답 도구 → 예측 도구, refuse는 사유까지), 인자별 오류(도구 이름은 맞고 인자가 틀린 문항에서
  정규형이 다른 인자), `period_out_of_range` 정답인데 거부하지 않은 문항 목록. 이 필드가 없는 이전 run은 `rescore`로 채운다.
