# 도구 계획 파인튜닝 — GPU Pod·RNGD 실행 순서 (한 장)

확장 경로 작업이다. 채점 경로(`run_batch.py`·`LLM_*`)는 건드리지 않는다. 결과물·제공 데이터는 커밋하지 않는다.
소요시간은 **추정**이다(계산 근거를 함께 적음). 실제 값은 단계마다 기록해 PR 본문에 붙인다.

## 환경변수 (자리표시자, 값은 `.env`·셸에만)

| 변수 | 뜻 |
|---|---|
| `WATT_DATA_DIR` | Pod에 올린 제공 데이터 폴더 |
| `EXT_LLM_BASE_URL`·`EXT_LLM_MODEL` | 평가 대상 엔드포인트·모델(`watt_ai.ext.config`) |
| `HF_TOKEN` | HF 쓰기 토큰(huggingface_hub가 자동으로 읽는다) |
| `HF_REPO_ID` | 결과를 올릴 HF private 저장소(`<조직>/<이름>`) |
| `RUN_ID` | 이번 실행 이름(아래 준비 단계에서 만든다) |

## 준비 (공통, 20~30분)

**제공 데이터 올리기(노트북 → Pod).** 커밋하지 않고 원본 바이트 그대로 묶어 보낸다. 외부 클라우드에 올려도 되는지는 팀 규칙을 따른다.
작업이 끝나면 Pod에서 지운다.

```bash
# 노트북
tar czf provided.tgz -C data/provided .
scp -P <SSH 포트> provided.tgz root@<Pod 주소>:/workspace/      # 또는: runpodctl send provided.tgz (Pod에서 runpodctl receive <코드>)
```

```bash
# Pod
git clone <저장소> /workspace/watt-service && cd /workspace/watt-service && git checkout <PR 커밋>
mkdir -p /workspace/watt-data && tar xzf /workspace/provided.tgz -C /workspace/watt-data
export WATT_DATA_DIR=/workspace/watt-data
(cd "$WATT_DATA_DIR" && sha256sum -c /workspace/watt-service/data/provided/SHA256SUMS)   # 모두 OK
uv sync --all-packages
uv run python -m watt_data.paths --verify                                              # DATA_OK
uv run python -m watt_ai.ext.finetune --out out/finetune                               # 같은 커밋·시드 → 로컬과 같은 데이터
sha256sum out/finetune/train.jsonl out/finetune/eval.jsonl                              # 로컬 값과 대조, summary.json leakage.passed=true
export RUN_ID=p3a01-$(date +%Y%m%d)-$(git rev-parse --short HEAD)
```

**가상환경 두 개(서빙용 vLLM / 학습용).** torch 버전이 서로 다를 수 있어 나눈다. 설치는 pip 대신 uv(캐시는 `/workspace`에 두어 Pod 재시작 후에도 재사용).

```bash
export UV_CACHE_DIR=/workspace/uv-cache
apt-get update && apt-get install -y ninja-build                                         # vLLM 엔진 초기화에 필요(아래 문제 해결)
uv venv /workspace/venv-serve --python 3.12
uv pip install --python /workspace/venv-serve/bin/python "vllm==0.32.0"
/workspace/venv-serve/bin/vllm download-kernels                                          # 커널 미리 받기(서버 첫 시작 실패 방지)
uv venv /workspace/venv-train --python 3.12                                              # 빈 venv(시스템 torch를 섞지 않는다)
uv pip install --python /workspace/venv-train/bin/python -r ai/finetune/requirements.txt \
  --extra-index-url https://download.pytorch.org/whl/cu132 --extra-index-url https://download.pytorch.org/whl/cu130 --index-strategy unsafe-best-match
/workspace/venv-train/bin/python -c "import torch, torchvision, peft, trl; print(torch.__version__, torchvision.__version__, torch.cuda.is_available())"
mkdir -p /workspace/logs out/plan_accuracy /workspace/models
```

학습 venv 고정 버전(requirements.txt): **2026-10-29 Pod에서 실제 학습에 성공한 조합**(H100 PCIe 80GB, 드라이버 CUDA 13.2) —
torch 2.15.0+cu132, torchvision 0.29.1+cu130, transformers 4.53.2, peft 0.16.0, trl 0.19.1.
torch(cu132)와 torchvision(cu130)의 CUDA 표기가 다르지만 이 조합으로 학습이 정상 진행돼 그대로 고정했다.

**환경 문제 해결(실측 환경: vLLM 0.32.0, H100 PCIe 80GB, 드라이버 CUDA 13.2).**

| 증상(로그) | 원인 | 해결 |
|---|---|---|
| (학습) `from peft import LoraConfig`에서 `RuntimeError: operator torchvision::nms does not exist` | `--system-site-packages` venv에 uv가 requirements 의존성으로 새 torch를 깔았고, 시스템 torchvision은 Pod 이미지 torch용이라 빌드 불일치 | 빈 venv에 requirements의 torch·torchvision 짝을 PyTorch 인덱스에서 함께 설치(위 명령). `train_lora.py --check-only`가 학습 import를 먼저 확인하고 `preflight.json`의 `imports`에 버전을 남긴다 |
| `Engine core initialization failed` | 그 위에 `FileNotFoundError: ... 'ninja'` — 커널 JIT 빌드에 ninja 실행 파일이 없음 | `apt-get install -y ninja-build`, `vllm download-kernels` 후 서버를 다시 띄운다 |
| (FP8 서빙) "NVCC version must be at least 12.9" 경고 뒤 `deepgemm_post_process_fp8_weight_block`에서 `Engine core initialization failed` | GPU Pod nvcc가 12.9 미만(`nvcc --version`). 가중치 로딩은 정상이고 DeepGEMM 가중치 후처리 단계에서 실패 — 변환본(`quantize_fp8.py`) 문제가 아님 | FP8 서빙을 `VLLM_USE_DEEP_GEMM=0`으로 띄운다(e1 실측: bf16 대비 ±1%p 이내). BF16 서빙·RNGD Pod(`furiosa-llm serve`)에는 해당 없음 |
| (새 Pod) `huggingface-cli download`가 `hf_transfer` 패키지가 없다며 실패 | Pod 이미지가 `HF_HUB_ENABLE_HF_TRANSFER=1`을 켜 두었는데 venv에 `hf_transfer`가 없음 | `uv pip install --python /workspace/venv-train/bin/python hf_transfer` 후 다시 받는다(2026-10-30 새 Pod에서 확인) |
| (HF 업로드) 어댑터 업로드가 README 메타데이터 오류로 거부 | `--base`를 로컬 폴더로 주면 PEFT가 그 경로를 `adapter_config.json`·README `base_model:`에 씀 | `train_lora.py`가 저장 직후 `--base-id`(HF id, `--base`가 HF id면 그 값)로 고쳐 쓴다. 이미 저장된 어댑터: `python ai/finetune/adapter_meta.py <어댑터 폴더> --base-id Qwen/Qwen3-8B` |

서버는 `nohup`으로 백그라운드 실행하고 로그를 파일로 남긴다(SSH가 끊겨도 계속 돈다). 준비되면 `/v1/models`가 응답한다.

- GPU: 40GB 이상(A100 40/80GB, L40S, H100). 서빙과 학습은 같은 GPU에서 순서대로 한다(동시에 띄우지 않는다).
- 모델 revision은 처음 받을 때 커밋 해시를 적어 두고 이후 모든 명령에 `--revision`으로 고정한다.
  e1·e2·e3에 쓴 베이스 `Qwen/Qwen3-8B` revision은 **`b968826d9c46dd6066d109eabc6255188de91218`**이다(로컬 폴더로 학습해 e1·e2·e3 `manifest.json`의 revision은 `None`으로 남았다. 이 값이 기록이다).

## 1. 베이스 Qwen3-8B 기준선 (30~50분)

```bash
nohup /workspace/venv-serve/bin/vllm serve Qwen/Qwen3-8B --revision <커밋> --host 127.0.0.1 --port 8000 \
  --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 > /workspace/logs/vllm_base.log 2>&1 &
until curl -sf http://127.0.0.1:8000/v1/models > /dev/null; do sleep 10; done; echo ready   # 적재 3~5분, 실패하면 로그 끝을 본다
export EXT_LLM_BASE_URL=http://127.0.0.1:8000/v1 EXT_LLM_MODEL=Qwen/Qwen3-8B EXT_LLM_TEMPERATURE=0
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune --label base-bf16-gpu --limit 20 --out out/plan_accuracy/smoke.json
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune --label base-bf16-gpu --out out/plan_accuracy/base_bf16_gpu_synthetic.json
uv run python -m watt_ai.eval.plan_accuracy run --dataset public    --data out/finetune --label base-bf16-gpu --out out/plan_accuracy/base_bf16_gpu_public.json
```

- 시간: 합성 800문항 × 문항당 0.5~1.5초(프롬프트 약 4천 토큰 prefill + 짧은 출력, 순차 요청) = 400~1,200초 ≈ 7~20분, 공개 20문항 1분 미만.
- smoke에서 `parse_sources.content`가 0인지 먼저 본다(아니면 서버 파서 옵션 확인).
- 불일치 확인과 다시 채점(모델 재호출 없음):

```bash
# 한 도구의 불일치 문항: 예측 인자 모양별 건수 + 정답·예측 예시 5건
uv run python -m watt_ai.eval.plan_accuracy examples out/plan_accuracy/base_bf16_gpu_synthetic.json --tool list_facilities --n 5
# 정규화·채점 규칙이나 생성기 정답(--relabel, 같은 커밋으로 out/finetune을 다시 만든 뒤)이 바뀌었을 때 기준선 갱신
uv run python -m watt_ai.eval.plan_accuracy rescore out/plan_accuracy/base_bf16_gpu_synthetic.json --data out/finetune \
  --relabel --out out/plan_accuracy/base_bf16_gpu_synthetic_rescored.json
```

## 2. `train_lora.py --check-only` (5~10분)

```bash
python ai/finetune/train_lora.py --data out/finetune --base Qwen/Qwen3-8B --revision <커밋> --out out/lora_e1 --epochs 1 --check-only
```

- 확인: 학습 import(`preflight.json`의 `imports`: torch·torchvision·transformers·peft·trl·datasets 버전, 실패하면 종료 코드 2), 템플릿 일치(50건), `preflight.json`의 `lengths`(가장 긴 샘플·평균·p99 토큰, 정해진 `max_seq_length`).
- `preflight.json`의 `training_estimate`가 **실측 평균 토큰**으로 예상 학습 시간을 낸다(처리량은 `--throughput` 가정값, 기본 2000·4000 토큰/초).
  3단계 시간은 이 값으로 다시 잡는다.
- `lengths.total_max`가 4단계 빌드의 `--max-model-len 8192` 안에 드는지도 본다(넘으면 빌드 옵션을 다시 정한다).
- **실측(2026-10-29, H100 PCIe 80GB, 커밋 `8affd65`)**: 템플릿 일치 50건, `total_max` 4,786토큰 → `max_seq_length` 4,864,
  1 epoch 예상 1.31~2.61시간(처리량 4,000~2,000 토큰/초 가정). 8192 안에 들어 빌드 옵션은 그대로 둔다.
  **학습 실측(같은 Pod, 3단계)**: 처리량 약 3,000 토큰/초, step당 약 25초 → 1 epoch(250 step) 약 1시간 45분 — 예상 범위 안.

## 2-1. FP8 양자화 스크립트 검증: 베이스 → FP8 ↔ 공식 `Qwen/Qwen3-8B-FP8` (30~50분, 1단계 평가와 병행 가능)

RNGD `fxb build` 레지스트리에는 Qwen3-8B가 FP8(공식 형식)으로만 등록돼 있다(BF16 베이스는 dry-run에서 `quant_method=None`으로 실패,
`Qwen/Qwen3-8B-FP8`·`furiosa-ai/Qwen3-8B-FP8`은 통과). 그래서 병합본을 `quantize_fp8.py`로 공식 FP8 형식에 맞춰 양자화한 뒤 빌드한다.
학습 전에 베이스로 이 스크립트가 공식 형식을 재현하는지 먼저 확인한다.

```bash
huggingface-cli download Qwen/Qwen3-8B     --revision <커밋> --local-dir /workspace/models/Qwen3-8B
huggingface-cli download Qwen/Qwen3-8B-FP8 --revision <커밋> --local-dir /workspace/models/Qwen3-8B-FP8
python ai/finetune/quantize_fp8.py quantize --source /workspace/models/Qwen3-8B \
  --reference /workspace/models/Qwen3-8B-FP8 --out out/base_fp8 --device cuda
python ai/finetune/quantize_fp8.py verify --candidate out/base_fp8 --reference /workspace/models/Qwen3-8B-FP8 \
  --original /workspace/models/Qwen3-8B --report out/base_fp8_verify.json
```

- 시간: 다운로드 약 24GB(BF16 16GB + FP8 8GB) 10~20분, 양자화(GPU) 5~10분, 검증(텐서 단위 비교) 10~20분 — 추정.
- 통과 기준: `metadata.match = true`(텐서 이름 집합·dtype·shape가 공식과 같음, 종료 코드 0), `kept_exact.rate = 1.0`.
  `fp8_byte_match`·`scale_rel_error`는 기록한다(반올림 방식 차이로 100%가 아닐 수 있다).
  `dequant_rel_error`의 candidate와 reference가 비슷하면(같은 자릿수) 스케일 해석(복원 = q × s)이 공식과 같다는 근거다.
- 목표 형식(어떤 텐서를 FP8로, 스케일 이름·dtype·shape, 그대로 두는 텐서)은 공식 폴더의 config·헤더에서 읽는다.
  `quantize_manifest.json`의 `plan`에 그 결과(스케일 dtype·접미어, 그대로 두는 텐서 목록)가 남는다.
- `out/base_fp8`은 4단계 RNGD 빌드 입력으로 그대로 쓴다(병합본과 같은 스크립트·같은 정밀도).
- **실측(2026-10-29, H100 PCIe 80GB, 커밋 `8affd65`)**: 종료 코드 0, `metadata.match = true`, `kept_exact.rate = 1.0`,
  `scale_rel_error = 0.0`(스케일이 공식본과 같음), `fp8_byte_match` 평균 97.0%, `dequant_rel_error` 우리 2.651% / 공식 2.661%.
  판정: 스케일 계산은 공식본과 같고 복원 오차도 같은 수준이다. 바이트 차이(3%)는 FP8 반올림 경계에서 생긴 차이로 본다.
  최종 판정은 4-A 관문(RNGD 평가 지표 비교)에서 한다.
- 공식 양자화 도구(Furiosa SDK 등): 저장소 문서·P3-I02 기록에서 찾지 못함 — **대안 미확인**. 그래서 이 스크립트를 쓰고, 공식본과의 일치는 위 검증과 4단계 관문으로 확인한다.

## 3. 학습(1 epoch) → 병합 → GPU에서 BF16·FP8 각각 평가

**학습 시간 계산(추정, `--check-only` 실측으로 다시 계산).**

```
학습 토큰 수 = 학습 샘플 수 × epoch × 샘플당 평균 토큰
             = 4,000 × 1 × 약 4,125(프롬프트 약 10,000자 기준 추정) ≈ 1,650만 토큰
학습 시간    = 학습 토큰 수 ÷ 처리량(토큰/초) ÷ 3,600
  A100 (2,000 토큰/초 가정): 16,500,000 ÷ 2,000 ÷ 3,600 ≈ 2.3시간
  H100 (4,000 토큰/초 가정): 16,500,000 ÷ 4,000 ÷ 3,600 ≈ 1.15시간
2 epoch면 두 배: 3,300만 토큰 → A100 약 4.6시간, H100 약 2.3시간
(패딩·평가·체크포인트 저장 시간 제외)
```

```bash
pkill -f "vllm serve"; sleep 15; nvidia-smi --query-gpu=memory.used --format=csv     # 같은 GPU: 서버를 먼저 내린다(수백 MiB 이하)
mkdir -p out/lora_e1
PYTHONUNBUFFERED=1 nohup /workspace/venv-train/bin/python ai/finetune/train_lora.py --data out/finetune \
  --base Qwen/Qwen3-8B --revision <커밋> --out out/lora_e1 --epochs 1 --max-seq-length 4864 > out/lora_e1/train.log 2>&1 &
echo $! > out/lora_e1/train.pid
# 끝나면(out/lora_e1/manifest.json 생김) 병합·양자화·평가
/workspace/venv-train/bin/python ai/finetune/merge.py --base Qwen/Qwen3-8B --revision <커밋> --adapter out/lora_e1/adapter --out out/merged_e1
# 병합본 → 공식 FP8 형식(RNGD 빌드 입력, GPU FP8 평가 입력). 기준은 2-1에서 받은 공식 폴더
/workspace/venv-train/bin/python ai/finetune/quantize_fp8.py quantize --source out/merged_e1 \
  --reference /workspace/models/Qwen3-8B-FP8 --out out/merged_e1_fp8 --device cuda

# lora-bf16-gpu: 병합 BF16
nohup /workspace/venv-serve/bin/vllm serve out/merged_e1 --host 127.0.0.1 --port 8000 --served-model-name lora-bf16 \
  --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 > /workspace/logs/vllm_lora_bf16.log 2>&1 &
until curl -sf http://127.0.0.1:8000/v1/models > /dev/null; do sleep 10; done
export EXT_LLM_MODEL=lora-bf16
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune --label lora-bf16-gpu --out out/plan_accuracy/lora_bf16_gpu_synthetic.json
uv run python -m watt_ai.eval.plan_accuracy run --dataset public    --data out/finetune --label lora-bf16-gpu --out out/plan_accuracy/lora_bf16_gpu_public.json

# lora-fp8-gpu: 같은 병합본을 FP8로 양자화한 것 (서버를 내리고 다시 띄운다)
pkill -f "vllm serve"; sleep 15
VLLM_USE_DEEP_GEMM=0 nohup /workspace/venv-serve/bin/vllm serve out/merged_e1_fp8 --host 127.0.0.1 --port 8000 --served-model-name lora-fp8 \
  --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 > /workspace/logs/vllm_lora_fp8.log 2>&1 &
until curl -sf http://127.0.0.1:8000/v1/models > /dev/null; do sleep 10; done
export EXT_LLM_MODEL=lora-fp8
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune --label lora-fp8-gpu --out out/plan_accuracy/lora_fp8_gpu_synthetic.json
uv run python -m watt_ai.eval.plan_accuracy run --dataset public    --data out/finetune --label lora-fp8-gpu --out out/plan_accuracy/lora_fp8_gpu_public.json
```

- 시간(1 epoch): 학습 1.31~2.61시간(H100 PCIe, 2단계 실측 토큰 기준) + 병합 10분 + 양자화 5~10분 + 업로드 15~30분(병합본 약 16GB + FP8 약 8GB) + 평가 2회 40~60분.
- **FP8 서빙 조건**: `lora-fp8-gpu`는 `VLLM_USE_DEEP_GEMM=0`(DeepGEMM 끔)으로 쟀다(e1 실측: 인자 일치 87.1%, bf16 86.1% — ±1%p 이내). 다시 잴 때 같은 조건을 쓴다.
  이유: GPU Pod nvcc < 12.9라 DeepGEMM 가중치 후처리에서 엔진 초기화가 실패한다(준비 절 환경 문제 해결 표). RNGD Pod에는 해당 없음.
- **양자화 손실 분리**: `lora-bf16-gpu` 대 `lora-fp8-gpu`(같은 GPU·같은 vLLM·같은 병합본, 정밀도만 다름). 파인튜닝 효과는 `base-bf16-gpu` 대 `lora-bf16-gpu`.
- FP8 블록 양자화 서빙은 GPU·vLLM 버전에 따라 지원이 다르다(H100·L40S 등 FP8 지원 GPU 권장). A100이면 먼저 `--limit 20` smoke로 뜨는지 확인하고,
  안 되면 `lora-fp8-gpu` 열은 "미측정(GPU 미지원)"으로 남긴다.
- 학습 시작 직전 프롬프트 마스킹 확인이 실패하면 멈춘다(TRL 버전 확인).

**학습 중 확인.** 1 epoch = 4,000 ÷ (배치 4 × 누적 4) = 250 step, 10 step마다 손실 한 줄(25줄), epoch 끝에 평가 손실(홀드아웃 800건)과 저장.

```bash
tail -f out/lora_e1/train.log                                                           # 진행률(step/250, s/it)
grep -o "{'loss'[^}]*}" out/lora_e1/train.log | tail -5                                 # loss·grad_norm·learning_rate
nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu --format=csv -l 60      # GPU 메모리·사용률
kill -0 "$(cat out/lora_e1/train.pid)" && echo running                                   # 살아 있는지
```

| 볼 것 | 정상 | 이상 신호 → 조치 |
|---|---|---|
| loss | 낮게 시작해 완만히 줄어든다. 실측: 10 step 0.02 → 43 step 0.01(completion이 대부분 정해진 JSON 형식이라 처음부터 낮다) | 50 step이 지나도 처음 값의 절반 위 → lr 확인 / `nan`·`inf` → 중단 / 정확히 0.0이 이어짐 → 라벨이 비었는지 의심(마스킹은 학습 시작 직전 `verify_masking`이 실제 배치로 확인한다) |
| grad_norm | 초반 이후 안정 | 계속 커지거나 급등이 반복 → 중단하고 `--lr` 낮춤 |
| GPU 메모리 | 첫 몇 step 뒤 일정(80GB 안) | `CUDA out of memory` → `--batch-size 2 --grad-accum 8`(실효 배치 16 유지)로 다시 시작 |
| 속도 | step당 약 25초, 250 step 약 1시간 45분(H100 PCIe 실측) | 사용률이 계속 낮고 예상의 1.5배를 넘김 → 다른 프로세스가 GPU를 쓰는지 확인 |
| 끝 | `manifest.json`의 `train_loss`·`eval.eval_loss` | eval_loss가 train_loss보다 훨씬 크면 홀드아웃 일반화 부족 신호(평가 결과와 함께 본다) |
- **2 epoch를 더 돌릴지**: 1 epoch 결과에서 합성 홀드아웃 strict 인자 완전 일치율이 베이스보다 충분히 오르지 않았고,
  학습 손실이 아직 내려가는 중이면 `--epochs 2 --out out/lora_<데이터>_ep2`로 처음부터 다시 학습한다(추가 A100 약 4.6시간 / H100 약 2.3시간).
  홀드아웃은 오르는데 공개 질문 결과가 떨어지면 과적합을 의심하고 늘리지 않는다. 같은 방식으로 병합·양자화·평가하고 라벨에 `-ep2`를 붙인다
  (`e1`·`e2`는 합성 데이터 버전 이름이다, 3-E2).

## 3-E2. 합성 데이터 e2로 다시 학습 → e2 eval로 통일 평가

e1 회귀 경위와 e2 변경은 [notes/e2-데이터-경위.md](notes/e2-데이터-경위.md). **시작 조건:** e1의 `lora-fp8-gpu` 평가가 끝났고
`feat/ai-p3-a01-e2-data`를 push했다. 그 전까지 GPU·RNGD Pod는 b77dfce에 고정한다. e1 산출물(`out/finetune`, `out/lora_e1`, `out/merged_e1*`)은 지우지 않는다.

**환경 메모(실제 운영).**
- 커밋을 옮긴 뒤에는 다른 명령보다 `uv sync --all-packages`를 먼저 한다(병합된 main의 의존성이 다를 수 있다).
- Pod를 Stop하면 `/workspace` 밖(uv, tmux, apt 패키지 — `ninja-build` 등)이 사라진다. 다시 시작하면 준비 절의 설치를 다시 한다
  (`/workspace` 안의 venv·uv 캐시·모델·`out/`은 남는다).
- 회귀 확인·`compare`·HF 업로드는 GPU가 필요 없다. 이 단계만 남았으면 Pod를 CPU로 시작해도 된다.
- 베이스 가중치는 2-1에서 받은 로컬 폴더(`/workspace/models/Qwen3-8B`)를 쓴다(e1 `manifest.json`의 `base`도 이 폴더였고 e2도 같은 가중치로 학습했다).
  명령의 `<…>` 자리표시자는 값으로 바꿔 넣는다. `<커밋>`을 글자 그대로 넣으면 셸이 `<`를 입력 리다이렉션으로 읽어 명령이 실패한다.

| 데이터 | train.jsonl | eval.jsonl | eval 버전(문항·도구 sha256 앞 8자) |
|---|---|---|---|
| e1 (b77dfce) | `24ef0233…2da139` | `0afae06e…fcc3da9d` | `0afae06e·1726dd3e` |
| e2 | `314a08ed758c9aae38c752c73860f6a5be993ff9578860e893a3b902894baedc` | `f31c37404168695537b49e646acf3e979b1fd41c5f5667d1b108ed359e6f8f81` | `f31c3740·551c8ffe` |

```bash
# 노트북 (lora-fp8-gpu 평가가 끝난 뒤)
git push -u origin feat/ai-p3-a01-e2-data
git rev-parse HEAD                                                                       # <e2 커밋>, Pod에 고정할 값

# Pod: e2 커밋으로 옮기고 데이터를 다시 만든다(e1 데이터 out/finetune은 그대로 둔다)
cd /workspace/watt-service && git fetch origin && git checkout --detach <e2 커밋>
export WATT_DATA_DIR=/workspace/watt-data UV_CACHE_DIR=/workspace/uv-cache
uv sync --all-packages
uv run python -m watt_ai.ext.finetune --out out/finetune_e2 > /workspace/logs/gen_e2.json
sha256sum out/finetune_e2/train.jsonl out/finetune_e2/eval.jsonl                         # 위 표 e2 값과 같아야 한다(다르면 멈춘다)
python3 -c "import json; s=json.load(open('out/finetune_e2/summary.json')); c=s['feature_coverage']; print(s['leakage']['passed'], c['passed'], c['uncovered'], list(c['intentionally_uncovered']))"
#   True True [] ['mix_two_periods']
export RUN_ID=<e1 RUN_ID>                                                               # e1과 공유(HF 폴더는 _e2로 구분, 산출물 저장 절)

# 학습 전 점검: 도구 enum이 늘어 프롬프트가 92자 길어졌다(e1 total_max 4,786토큰 → e1의 4864로는 모자랄 수 있다).
# 학습 명령은 --max-seq-length를 생략해 실측 길이로 정하게 한다(잘리는 샘플 0, 값은 preflight.json에 남는다)
pkill -f "vllm serve"; sleep 15
mkdir -p out/lora_e2
/workspace/venv-train/bin/python ai/finetune/train_lora.py --data out/finetune_e2 \
  --base /workspace/models/Qwen3-8B --base-id Qwen/Qwen3-8B --out out/lora_e2 --epochs 1 --check-only
python3 -c "import json; p=json.load(open('out/lora_e2/preflight.json')); print(p['lengths'])"   # total_max·max_seq_length 확인

# 학습(약 1시간 45분, H100 PCIe e1 실측) → 병합 → FP8
PYTHONUNBUFFERED=1 nohup /workspace/venv-train/bin/python ai/finetune/train_lora.py --data out/finetune_e2 \
  --base /workspace/models/Qwen3-8B --base-id Qwen/Qwen3-8B --out out/lora_e2 --epochs 1 > out/lora_e2/train.log 2>&1 &
echo $! > out/lora_e2/train.pid
# 끝나면(out/lora_e2/manifest.json 생김)
/workspace/venv-train/bin/python ai/finetune/merge.py --base /workspace/models/Qwen3-8B --adapter out/lora_e2/adapter --out out/merged_e2
/workspace/venv-train/bin/python ai/finetune/quantize_fp8.py quantize --source out/merged_e2 \
  --reference /workspace/models/Qwen3-8B-FP8 --out out/merged_e2_fp8 --device cuda
```

**e2 eval로 통일 평가.** 프롬프트의 도구 목록이 바뀌어(문항·정답은 e1과 같다) e1 run을 다시 채점(`rescore`)하는 것으로는 안 되고 모델을 다시 부른다.
베이스와 e1 모델도 e2 eval로 다시 평가한다. 공개 질문도 프롬프트에 같은 도구 목록이 들어가므로 다시 돈다.

```bash
export EXT_LLM_BASE_URL=http://127.0.0.1:8000/v1 EXT_LLM_TEMPERATURE=0; unset EXT_LLM_EXTRA_BODY
mkdir -p out/plan_accuracy/e2eval
serve_eval() {   # $1 모델 폴더, $2 라벨: 띄우고 → smoke → 합성·공개 평가 → 내린다
  pkill -f "vllm serve"; sleep 15
  # FP8 병합본은 e1 lora-fp8-gpu 실측과 같은 조건(DeepGEMM 끔)으로 띄운다. BF16에는 영향 없음
  VLLM_USE_DEEP_GEMM=0 nohup /workspace/venv-serve/bin/vllm serve "$1" --host 127.0.0.1 --port 8000 --served-model-name "$2" \
    --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 > "/workspace/logs/vllm_$2.log" 2>&1 &
  until curl -sf http://127.0.0.1:8000/v1/models > /dev/null; do sleep 10; done
  export EXT_LLM_MODEL="$2"
  uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune_e2 --label "$2" --limit 20 \
    --out "out/plan_accuracy/e2eval/$2_smoke.json" || return 1                          # parse_sources.content 0 확인
  for set in synthetic public; do
    uv run python -m watt_ai.eval.plan_accuracy run --dataset $set --data out/finetune_e2 --label "$2" \
      --out "out/plan_accuracy/e2eval/$2_$set.json"
  done
}
serve_eval /workspace/models/Qwen3-8B base-bf16-gpu          # 2-1에서 받은 베이스(1단계와 같은 revision)
serve_eval out/merged_e1             lora-e1-bf16-gpu
serve_eval out/merged_e2             lora-e2-bf16-gpu
serve_eval out/merged_e2_fp8         lora-e2-fp8-gpu
pkill -f "vllm serve"
```

- 시간: 모델당 적재 3~5분 + 합성 7~20분 + 공개 1분 → 4개 약 1~1.5시간(추정).
- 회귀 확인: 홀드아웃 3종(`rk_conditional`·`smp_peak`·`lf_since`)과 의도적 미커버 `mix_two_periods`를 템플릿별로 본다.

```bash
for label in base-bf16-gpu lora-e1-bf16-gpu lora-e2-bf16-gpu lora-e2-fp8-gpu; do
  python3 - "$label" <<'PY'
import json, sys
from collections import defaultdict
r = json.load(open(f"out/plan_accuracy/e2eval/{sys.argv[1]}_synthetic.json"))
acc = defaultdict(lambda: [0, 0, 0])
for s in r["samples"]:
    t = s["meta"]["template_id"]
    if t in ("rk_conditional", "smp_peak", "lf_since", "mix_two_periods"):
        acc[t][0] += 1; acc[t][1] += s["tool_match"]["strict"]; acc[t][2] += s["args_exact"]["strict"]
print(sys.argv[1], {t: f"tool {v[1]}/{v[0]} args {v[2]}/{v[0]}" for t, v in sorted(acc.items())})
PY
done
```

- GPU 4열 비교표(CPU로 가능). RNGD 2열(`base-fp8-rngd`·`lora-e2-fp8-rngd`)은 파일이 있을 때만 붙고, 없으면 빠진다.
  전체 6열 최종표는 5단계.

```bash
E=out/plan_accuracy/e2eval
for set in synthetic public; do
  runs=("$E/base-bf16-gpu_$set.json" "$E/lora-e1-bf16-gpu_$set.json" "$E/lora-e2-bf16-gpu_$set.json" "$E/lora-e2-fp8-gpu_$set.json")
  for f in "$E/base-fp8-rngd_$set.json" "$E/lora-e2-fp8-rngd_$set.json"; do [ -f "$f" ] && runs+=("$f"); done
  uv run python -m watt_ai.eval.plan_accuracy compare "${runs[@]}" --out "out/plan_accuracy/compare_gpu_$set.md"
done
```

- e1 평가(`out/plan_accuracy/*.json`, eval 버전 `0afae06e·1726dd3e`)는 지우지 않고 기록용으로 둔다. 최종 비교표에는 쓰지 않는다(5단계).
- RNGD(4단계)도 e2 eval로 다시 돈다: RNGD Pod를 같은 `<e2 커밋>`으로 옮겨 `out/finetune_e2`를 만들고(해시 확인),
  `merged_e2_fp8`을 HF에 올려 빌드한다. `base_fp8`(이미 빌드됨)과 `merged_e2_fp8`을 각각 띄워 4-A·4-B의 평가 명령을
  `--data out/finetune_e2`, 라벨 `base-fp8-rngd`·`lora-e2-fp8-rngd`, 출력 `out/plan_accuracy/e2eval/<라벨>_<set>.json`으로 돌린다(5단계 파일 이름).
  4-A 관문은 두 모델을 같은 eval로 비교하는 것이라 e1 eval 결과로 판정해도 된다(판정에 쓴 eval 버전을 함께 적는다).

## 3-E3. "N기" 개수 표현 데이터 e3로 학습 → e3 평가

e2 평가가 끝난 뒤 개수 표현("보령 4기")을 설비 ID 나열로 풀어 쓰는 질의를 학습에 더한 e3로 다시 학습한다.
라벨 규칙은 DEC-20261028-04 2절(개수 표현이 있으면 그 개수의 설비 ID를 나열, 없으면 본부 이름)이고 확정 내용과 진행 상황은
[notes/e2-데이터-경위.md](notes/e2-데이터-경위.md)의 "알려진 한계". **시작 조건:** e2 평가가 끝났고 `feat/ai-p3-a01-e3-count`를 push했다.
e2 산출물(`out/finetune_e2`, `out/lora_e2`, `out/merged_e2*`, `out/plan_accuracy/e2eval`)은 지우지 않는다.

**e3가 바꾼 것.** 학습에 "N기" 변형 약 8%(도구 6종, 도구마다 10%대)를 더했다. 기본 평가 `eval.jsonl`과 도구 목록은 e2와 바이트가 같아
e2 평가(base·e1·e2 열)를 다시 돌리지 않고 그대로 쓴다. 개수 표현 전용 평가 세트 `eval_count.jsonl`(180건)이 새로 생긴다.

| 데이터 | train.jsonl | eval.jsonl | eval_count.jsonl | tools.json |
|---|---|---|---|---|
| e2 | `314a08ed758c9aae…` | `f31c3740…` | 없음 | `551c8ffe…` |
| e3 | `1839070cda781b59f702fa8dd01f661b0ca37bb25f9748d2d7c2938cf6dc91cd` | `f31c37404168695537b49e646acf3e979b1fd41c5f5667d1b108ed359e6f8f81` | `cd236e0bb7fca49603cfe047d832f56da89a5dd5190429a1dd302e97aec91543` | `551c8ffeda9a5e211059cb3d3135ac5491639c11d682779a56ec251902578d25` |

eval 버전 표기(`compare`의 `eval 버전` 행)는 `eval.jsonl` 평가가 `f31c3740·551c8ffe`, `eval_count` 평가가 `eval_count:cd236e0b·551c8ffe`다.

```bash
# 노트북 (e2 평가가 끝난 뒤)
git push -u origin feat/ai-p3-a01-e3-count
git rev-parse HEAD                                                                       # <e3 커밋>, Pod에 고정할 값

# Pod: e3 커밋으로 옮기고 데이터를 다시 만든다(e2 데이터 out/finetune_e2는 그대로 둔다)
cd /workspace/watt-service && git fetch origin && git checkout --detach <e3 커밋>
export WATT_DATA_DIR=/workspace/watt-data UV_CACHE_DIR=/workspace/uv-cache
uv sync --all-packages
rm -f out/finetune_e3/.hash_ok                                                          # 이전 검증 표시를 먼저 지운다
uv run python -m watt_ai.ext.finetune --out out/finetune_e3 > /workspace/logs/gen_e3.json
# 네 해시가 모두 맞고 summary 점검이 True여야 학습할 수 있다. 하나라도 다르면 .hash_ok가 생기지 않아 아래 학습 단계가 막힌다
sha256sum -c - <<'SUMS' && python3 -c "import json; s=json.load(open('out/finetune_e3/summary.json')); c=s['count_expression']; ok=[s['leakage']['passed'], s['feature_coverage']['passed'], c['eval_count']['coverage']['passed']]; print(ok, c['train']['ratio_actual']); raise SystemExit(0 if all(ok) else 1)" && touch out/finetune_e3/.hash_ok && echo "e3 데이터 검증 통과: 학습 진행" || echo "e3 데이터 검증 실패: 여기서 멈춘다(학습 금지)"
1839070cda781b59f702fa8dd01f661b0ca37bb25f9748d2d7c2938cf6dc91cd  out/finetune_e3/train.jsonl
f31c37404168695537b49e646acf3e979b1fd41c5f5667d1b108ed359e6f8f81  out/finetune_e3/eval.jsonl
cd236e0bb7fca49603cfe047d832f56da89a5dd5190429a1dd302e97aec91543  out/finetune_e3/eval_count.jsonl
551c8ffeda9a5e211059cb3d3135ac5491639c11d682779a56ec251902578d25  out/finetune_e3/tools.json
SUMS
#   기대 출력: 파일 4개 OK, [True, True, True] 0.0848(건수 비율은 시드가 같으면 같다), "e3 데이터 검증 통과"
export RUN_ID=p3a01-20261029-8affd65                                                    # e1·e2와 공유(HF 폴더는 _e3로 구분). 8affd65는 e1 코드 커밋, e3 코드(<e3 커밋>)와 다르다

# 학습 전 점검 → 학습(약 1시간 45분, e2와 같은 크기) → 병합 → FP8
# 아래 학습 명령은 모두 .hash_ok가 있을 때만 실행된다(검증 실패 시 아무것도 실행되지 않는다)
pkill -f "vllm serve"; sleep 15
mkdir -p out/lora_e3
[ -f out/finetune_e3/.hash_ok ] && /workspace/venv-train/bin/python ai/finetune/train_lora.py --data out/finetune_e3 \
  --base /workspace/models/Qwen3-8B --base-id Qwen/Qwen3-8B --out out/lora_e3 --epochs 1 --check-only
python3 -c "import json; p=json.load(open('out/lora_e3/preflight.json')); print(p['lengths'])"   # 잘리는 샘플 0
[ -f out/finetune_e3/.hash_ok ] && { PYTHONUNBUFFERED=1 nohup /workspace/venv-train/bin/python ai/finetune/train_lora.py --data out/finetune_e3 \
  --base /workspace/models/Qwen3-8B --base-id Qwen/Qwen3-8B --out out/lora_e3 --epochs 1 > out/lora_e3/train.log 2>&1 &
  echo $! > out/lora_e3/train.pid; }
# 끝나면(out/lora_e3/manifest.json 생김)
/workspace/venv-train/bin/python ai/finetune/merge.py --base /workspace/models/Qwen3-8B --adapter out/lora_e3/adapter --out out/merged_e3
/workspace/venv-train/bin/python ai/finetune/quantize_fp8.py quantize --source out/merged_e3 \
  --reference /workspace/models/Qwen3-8B-FP8 --out out/merged_e3_fp8 --device cuda
```

**e3 평가.** 새 모델은 세 세트(합성 홀드아웃·공개 20건·개수 표현)로, 비교 열(base·e2)은 개수 표현 세트만 새로 돌린다
(합성·공개는 e2eval 결과를 그대로 쓴다: 문항·도구 목록 해시가 같다). `--split eval_count`는 `--data` 폴더의 `eval_count.jsonl`을 읽는다.

```bash
export EXT_LLM_BASE_URL=http://127.0.0.1:8000/v1 EXT_LLM_TEMPERATURE=0; unset EXT_LLM_EXTRA_BODY
mkdir -p out/plan_accuracy/e3eval
serve_eval() {   # $1 모델 폴더, $2 라벨, $3… 평가 세트(synthetic public count)
  pkill -f "vllm serve"; sleep 15
  VLLM_USE_DEEP_GEMM=0 nohup /workspace/venv-serve/bin/vllm serve "$1" --host 127.0.0.1 --port 8000 --served-model-name "$2" \
    --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 > "/workspace/logs/vllm_$2.log" 2>&1 &
  until curl -sf http://127.0.0.1:8000/v1/models > /dev/null; do sleep 10; done
  export EXT_LLM_MODEL="$2"
  uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune_e3 --label "$2" --limit 20 \
    --out "out/plan_accuracy/e3eval/$2_smoke.json" || return 1                          # parse_sources.content 0 확인
  for set in "${@:3}"; do
    case $set in count) opts="--dataset synthetic --split eval_count";; *) opts="--dataset $set";; esac
    uv run python -m watt_ai.eval.plan_accuracy run $opts --data out/finetune_e3 --label "$2" \
      --out "out/plan_accuracy/e3eval/$2_$set.json"
  done
}
serve_eval out/merged_e3     lora-e3-bf16-gpu synthetic public count
serve_eval out/merged_e3_fp8 lora-e3-fp8-gpu  synthetic public count
serve_eval /workspace/models/Qwen3-8B base-bf16-gpu count
serve_eval out/merged_e2     lora-e2-bf16-gpu count
pkill -f "vllm serve"
```

- 시간: 모델당 적재 3~5분 + 합성 7~20분 + 공개 1분 + 개수 세트 2~5분 → 약 1~1.5시간(추정).
- 읽는 법: `eval_count`의 문항 meta에 `tags`가 있다(`unseen`·`seen`·`control`, 집합 종류, `shape_visible`·`shape_hidden`).
  `shape_hidden`(본부 이름으로 답해도 펼친 설비 집합이 같은 문항)은 strict·lenient가 구별하지 못하므로 `shape_visible`만 따로 본다.
- 확인 3가지: ① 합성 홀드아웃(800건)이 e2보다 떨어지지 않았는가(개수 표현 학습이 다른 질의를 해치지 않았는가), ② `unseen` 문항의
  `shape_visible` 인자 일치(처음 보는 문구에도 ID를 나열하는가), ③ `control` 문항이 본부 이름을 유지하는가(개수 표현이 없는데 ID를 나열하면 과적용).

```bash
for label in base-bf16-gpu lora-e2-bf16-gpu lora-e3-bf16-gpu lora-e3-fp8-gpu; do
  python3 - "$label" <<'PY'
import json, sys
from collections import defaultdict
r = json.load(open(f"out/plan_accuracy/e3eval/{sys.argv[1]}_count.json"))
acc = defaultdict(lambda: [0, 0, 0])
for s in r["samples"]:
    tags = s["meta"]["tags"]
    for key in {tags[0], tags[-1] if tags[0] != "control" else "control", "all"}:
        acc[key][0] += 1; acc[key][1] += s["tool_match"]["strict"]; acc[key][2] += s["args_exact"]["strict"]
print(sys.argv[1], {k: f"tool {v[1]}/{v[0]} args {v[2]}/{v[0]}" for k, v in sorted(acc.items())})
PY
done
```

- GPU 비교표(CPU로 가능). 합성·공개는 e2eval 결과와 e3eval 결과를 섞어 넘긴다(eval 버전 같음).

```bash
E2=out/plan_accuracy/e2eval; E3=out/plan_accuracy/e3eval
for set in synthetic public; do
  uv run python -m watt_ai.eval.plan_accuracy compare "$E2/base-bf16-gpu_$set.json" "$E2/lora-e2-bf16-gpu_$set.json" \
    "$E3/lora-e3-bf16-gpu_$set.json" "$E3/lora-e3-fp8-gpu_$set.json" --out "out/plan_accuracy/compare_e3_gpu_$set.md"
done
uv run python -m watt_ai.eval.plan_accuracy compare "$E3/base-bf16-gpu_count.json" "$E3/lora-e2-bf16-gpu_count.json" \
  "$E3/lora-e3-bf16-gpu_count.json" "$E3/lora-e3-fp8-gpu_count.json" --out out/plan_accuracy/compare_e3_gpu_count.md
```

- RNGD(4-C)도 `merged_e3_fp8`로 같은 세트를 돈다.

## 3-E4. plan_v2 프롬프트 + e4 데이터로 학습 → e4 평가

e3 평가의 보강 후보(5절)를 반영한 e4: 계획 프롬프트 `plan_v2`, N기 샘플을 다른 도구 샘플 **대체가 아닌 추가**, 개수 표현 없는 본부·설치유형 이름 유지 샘플, 없는 설비 거부 샘플.
`CURRENT_PLAN`은 `plan_v0`로 두고 `--prompt-version plan_v2`로 고른다(e3 재현 유지). 프롬프트 규칙(aggregation·기간 단위·도구 선택·SMP kind)은 도구 선언의 인자 정의에서 도출한 일반 규칙이다. **없는 설비 거부 추가 샘플(`gh_*`)의 동기는 별개다:** e3 평가에서 공개 20건 스키마 무효 1건이 존재하지 않는 설비 ID 호출로 집계됐고(아래 5절 e3 결과), 그 관찰이 e4 보강 후보로 올랐다. 공개 질문 원문·ID·정답값은 어떤 프롬프트·템플릿·데이터에도 쓰지 않았다. 동기가 공개 평가 집계라는 점은 규칙 5(`CLAUDE.md`)의 경계에 있어 확인했고, **멘토가 2026-11-01에 허용**했다(조건 4개). 팀 규칙("공개 질문 오류를 근거로 합성 템플릿을 추가·수정하지 않는다")의 **예외**이며 앞으로 같은 방식으로 유형을 추가하지 않는다. 기록: [DEC-20261101-01](../../docs/decisions/DEC-20261101-01-없는-설비-거부-합성샘플-허용.md)(승인).

**프롬프트 시도 경과(같은 e3 모델 `lora-e3-fp8-rngd`, RNGD, 프롬프트만 바꿔 합성 홀드아웃 800건 strict).** 학습 없이 프롬프트 효과만 본 실험이다.
e3는 plan_v0로 학습했으므로 학습 때 본 적 없는 프롬프트의 효과로 읽는다(제출 구성이 아니다).

| 프롬프트 | 도구 이름 일치 | 인자 완전 일치 | `get_monthly_series` 인자 / 이름 | `get_smp` 이름 | `get_daily_ranking` 이름 | 공개 20 스키마 유효(설계에 참고한 값) |
|---|---|---|---|---|---|---|
| plan_v0 | 98.8% | 95.0% | 77.4% / 100% | 100% | 100% | 95% |
| plan_v1 | 97.6% | 93.5% | 41.9% / 79.0% | 98.5% | 98.6% | 95% |
| plan_v2 | 97.6% | 96.0% | 91.9% / 100% | 83.8% | 92.8% | 100% |

- plan_v1은 "집계 방식(합계·평균·최댓값·최솟값)을 말했을 때만 aggregation"이라 적어 "최고 달과 최저 달" 질의를 `max`·`min` 두 번 호출로 읽게 했다(이중 호출 13건). plan_v2가 월별 값 도구는 최고·최저 달을 한 번에 돌려준다고 고쳤다.
- plan_v2의 새 회귀: SMP 최고·최저일 질의를 `get_daily_ranking`으로(11건), "조건인 날 중 상위 N일"을 `get_conditional_summary`로(5건) 부른다. 프롬프트 문구로 더 조이지 않고 e4 학습으로 푼다.
- 이 800건은 plan_v2를 만들면서 한 번 본 셋이라 개선은 낙관적으로 읽는다. e4 평가는 `--eval-seed`로 평가 문장만 새로 뽑은 평가셋을 더해 확인한다(아래 e4 평가 결과 절).
- plan_v1 데이터(`out/finetune_e4`, train `8fe6e94a…`, eval `2794c301…`, eval_count `3900d3e2…`)는 학습에 쓰지 않는다.

**e4 데이터(plan_v2, 2026-10-31 RNGD 서버 생성·검증).**

| 데이터 | train.jsonl (건수) | eval.jsonl (800) | eval_count.jsonl (180) | tools.json |
|---|---|---|---|---|
| e4 | `bdef3830b72e78fb6c5fcd882233a684610aa362c8ebe7c52cf4173b8cccd351` (4739) | `8da3da9946343e5bb2ab8d6be615a63006ed5cf20ba0a2eec1965fc8d9de20b9` | `ccdc58321ed541faa4287eb268bb1e0268a5a2ca4e282d3b4ac07013712e1cff` | `551c8ffeda9a5e211059cb3d3135ac5491639c11d682779a56ec251902578d25` (e3와 동일) |

- 학습 구성(`summary.json` `train_composition`): 본체 4000(= e2 학습) + N기 339 + 이름 유지 200 + 없는 설비 거부 200 = 4739. 추가 200건씩은 제안값이다.
- eval·eval_count의 질문·정답은 e3·e4(plan_v1)와 같다(`messages[1:]`·`meta` 비교 `True`). 해시가 다른 것은 system 프롬프트 때문이다.
- 검사(생성 직후): 누출 `True`, 기능 커버리지 `True`, eval_count 커버리지 `True`, `render.prompt_version` = `plan_v2`.
- eval 버전 표기: `eval.jsonl` 평가 `8da3da99·551c8ffe`, `eval_count` 평가 `eval_count:ccdc5832·551c8ffe`.

**[장소: 노트북 → RunPod GPU Pod]** 데이터 생성·학습·병합·FP8 양자화는 CUDA가 필요해 Pod에서 한다. RNGD 서버에서는 학습하지 않는다(서빙·평가만).

```bash
# 노트북: 이 문서 변경이 들어간 커밋을 push하고 값을 확인한다
git push -u origin feat/ai-p3-a01-model-profiles
git rev-parse HEAD                                                                       # <e4 커밋>, Pod에 고정할 값

# Pod: e4 커밋으로 옮기고 데이터를 다시 만든다(e2·e3 데이터는 그대로 둔다)
cd /workspace/watt-service && git fetch origin && git checkout --detach <e4 커밋>
export WATT_DATA_DIR=/workspace/watt-data UV_CACHE_DIR=/workspace/uv-cache
uv sync --all-packages
rm -f out/finetune_e4v2/.hash_ok                                                        # 이전 검증 표시를 먼저 지운다
uv run python -m watt_ai.ext.finetune --out out/finetune_e4v2 --prompt-version plan_v2 --count-mode add --keep-name-size 200 --ghost-size 200 > /workspace/logs/gen_e4v2.json
# 네 해시가 모두 맞고 summary 점검이 True여야 학습할 수 있다. 하나라도 다르면 .hash_ok가 생기지 않아 아래 학습 단계가 막힌다
sha256sum -c - <<'SUMS' && python3 -c "import json; s=json.load(open('out/finetune_e4v2/summary.json')); c=s['count_expression']; ok=[s['leakage']['passed'], s['feature_coverage']['passed'], c['eval_count']['coverage']['passed']]; print(ok, s['render']['prompt_version'], s['train_composition']['train_total']); raise SystemExit(0 if all(ok) and s['render']['prompt_version']=='plan_v2' else 1)" && touch out/finetune_e4v2/.hash_ok && echo "e4 데이터 검증 통과: 학습 진행" || echo "e4 데이터 검증 실패: 여기서 멈춘다(학습 금지)"
bdef3830b72e78fb6c5fcd882233a684610aa362c8ebe7c52cf4173b8cccd351  out/finetune_e4v2/train.jsonl
8da3da9946343e5bb2ab8d6be615a63006ed5cf20ba0a2eec1965fc8d9de20b9  out/finetune_e4v2/eval.jsonl
ccdc58321ed541faa4287eb268bb1e0268a5a2ca4e282d3b4ac07013712e1cff  out/finetune_e4v2/eval_count.jsonl
551c8ffeda9a5e211059cb3d3135ac5491639c11d682779a56ec251902578d25  out/finetune_e4v2/tools.json
SUMS
#   기대 출력: 파일 4개 OK, [True, True, True] plan_v2 4739, "e4 데이터 검증 통과"
export RUN_ID=p3a01-20261029-8affd65                                                    # e1~e3와 공유(HF 폴더는 _e4로 구분)

# 학습 전 점검 → 학습(e3보다 샘플이 약 18% 많아 약 2시간 안팎, 추정) → 병합 → FP8
# 아래 학습 명령은 모두 .hash_ok가 있을 때만 실행된다(검증 실패 시 아무것도 실행되지 않는다)
pkill -f "vllm serve"; sleep 15
mkdir -p out/lora_e4
[ -f out/finetune_e4v2/.hash_ok ] && /workspace/venv-train/bin/python ai/finetune/train_lora.py --data out/finetune_e4v2 \
  --base /workspace/models/Qwen3-8B --base-id Qwen/Qwen3-8B --out out/lora_e4 --epochs 1 --check-only
python3 -c "import json; p=json.load(open('out/lora_e4/preflight.json')); print(p['lengths'])"   # 잘리는 샘플 0
[ -f out/finetune_e4v2/.hash_ok ] && { PYTHONUNBUFFERED=1 nohup /workspace/venv-train/bin/python ai/finetune/train_lora.py --data out/finetune_e4v2 \
  --base /workspace/models/Qwen3-8B --base-id Qwen/Qwen3-8B --out out/lora_e4 --epochs 1 > out/lora_e4/train.log 2>&1 &
  echo $! > out/lora_e4/train.pid; }
# 끝나면(out/lora_e4/manifest.json 생김)
/workspace/venv-train/bin/python ai/finetune/merge.py --base /workspace/models/Qwen3-8B --adapter out/lora_e4/adapter --out out/merged_e4
/workspace/venv-train/bin/python ai/finetune/quantize_fp8.py quantize --source out/merged_e4 \
  --reference /workspace/models/Qwen3-8B-FP8 --out out/merged_e4_fp8 --device cuda
```

**[장소: RunPod → RNGD 서버]** 양자화가 끝나면 FP8 폴더를 HF private에 올리고, RNGD 서버에서 받아 빌드·서빙·평가한다(4-C와 같은 절차, 라벨만 e4).

```bash
# RunPod에서 올린다(out/merged_e4_fp8은 Pod에만 있다). HF_REPO_ID·RUN_ID·HF_TOKEN은 서버 ~/p3a01/env.sh와 같은 값.
# 최신 huggingface_hub는 명령 이름이 huggingface-cli가 아니라 hf다
uv run --with huggingface_hub hf upload "$HF_REPO_ID" out/merged_e4_fp8 "$RUN_ID/merged_e4_fp8" --private
# 여기부터 RNGD 서버: 받기 → 해시 확인 → 빌드. 작업 폴더는 env.sh의 $T(예: /tmp/std1-p3a01), 빌드 산출물은 $T/art/<이름>.fxb
source ~/p3a01/env.sh
hf download "$HF_REPO_ID" --include "$RUN_ID/merged_e4_fp8/*" --local-dir $T/models
(cd $T/models/$RUN_ID/merged_e4_fp8 && python3 -c "import json,hashlib,pathlib; m=json.load(open('quantize_manifest.json'))['shards']; print(all(hashlib.sha256(pathlib.Path(f).read_bytes()).hexdigest()==h for f,h in m.items()))")   # True
BUILD_OPTS="-tp 8 --max-model-len 8192 --concurrency 16 --compiler-cache-dir $T/cache"
fxb build $T/models/$RUN_ID/merged_e4_fp8 $T/art/merged_e4_fp8.fxb $BUILD_OPTS            # 출력 경로 형식은 e3 때(art/merged_e3_fp8.fxb)와 같다고 가정. 첫 e4 빌드 후 확정
# 서빙: 별도 터미널(tmux). 다른 서빙이 NPU를 잡고 있으면 먼저 내린다(pgrep -af furiosa-llm)
furiosa-llm serve $T/models/$RUN_ID/merged_e4_fp8 --fxb $T/art/merged_e4_fp8.fxb \
  --devices "npu:4" --host 127.0.0.1 --port 18005 --served-model-name lora-e4-fp8-rngd --no-enable-prefix-caching \
  --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 \
  --default-chat-template-kwargs '{"enable_thinking": false}'
# 평가 터미널: 서빙 모델 이름과 맞춘다(이전 라벨이 남아 있으면 요청이 전부 실패한다)
source ~/p3a01/env.sh
export EXT_LLM_BASE_URL=http://127.0.0.1:18005/v1 EXT_LLM_MODEL=lora-e4-fp8-rngd EXT_LLM_TEMPERATURE=0 REASONING_EFFORT=; unset EXT_LLM_EXTRA_BODY
curl -s -m 10 "$EXT_LLM_BASE_URL/models" | head -c 300; echo                                # lora-e4-fp8-rngd가 보여야 한다
# 데이터는 서버에서 같은 커밋으로 만든다(위 e4 데이터 블록의 생성·해시 확인과 같은 명령, 제공 데이터는 $WATT_DATA_DIR)
E=out/plan_accuracy/e4eval; mkdir -p $E
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune_e4v2 --label smoke --limit 20 --out /tmp/smoke.json   # request_errors 0, parse_sources에 error 없음
for set in synthetic public; do
  uv run python -m watt_ai.eval.plan_accuracy run --dataset $set --data out/finetune_e4v2 --label lora-e4-fp8-rngd --out $E/lora-e4-fp8-rngd_$set.json
done
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --split eval_count --data out/finetune_e4v2 --label lora-e4-fp8-rngd --out $E/lora-e4-fp8-rngd_count.json
# 비교(plan_v0 e3 / e3+plan_v2 / e4): 문항 파일 해시가 달라 eval 버전 경고가 나오는 것이 정상이다
uv run python -m watt_ai.eval.plan_accuracy compare out/plan_accuracy/e3eval/lora-e3-fp8-rngd_synthetic.json \
  out/plan_accuracy/e4v2eval/lora-e3-fp8-rngd-planv2_synthetic.json $E/lora-e4-fp8-rngd_synthetic.json --out out/plan_accuracy/compare_e3_e3v2_e4_synthetic.md
```

읽을 때 확인할 것:
① `get_smp`·`get_daily_ranking` 도구 이름 일치가 plan_v0 수준(100%)으로 돌아왔는가, ② `get_monthly_series` 이중 호출이 없는가, ③ 공개 20건 스키마 유효 100%가 유지되는가(1문항 차이는 노이즈),
④ 기존 800건은 plan_v2를 만들면서 본 셋이라 낙관적이다. `--eval-seed`로 평가 문장만 새로 뽑은 평가셋에서도 같은 방향인지 확인한다.
   (`--seed`를 바꾸면 안 된다: 홀드아웃 템플릿·별칭 선택이 함께 바뀌어 새 평가셋에 학습한 문구가 섞인다. `--eval-seed`는 평가 문장 추출만 바꾸고 홀드아웃은 `seed`로 고정한다.
   평가 전용 폴더에 만들고 학습에 쓰지 않는다. 같은 학습 데이터의 `train.jsonl`과 문장이 겹치지 않는지 아래 명령으로 확인한다.)

```bash
# 독립 평가셋(평가 전용). 옵션은 e4 데이터와 같고 --eval-seed만 다르다
uv run python -m watt_ai.ext.finetune --out out/finetune_e4v2_evalB --prompt-version plan_v2 --count-mode add --keep-name-size 200 --ghost-size 200 --eval-seed 20261101 > gen_e4v2_evalB.json
# 학습에 쓴 e4 데이터(out/finetune_e4v2/train.jsonl)와 평가 문장이 겹치면 안 된다(0이어야 한다)
python3 - <<'PY'
import json
q = lambda f: {json.loads(l)['messages'][1]['content'] for l in open(f)}
train = q('out/finetune_e4v2/train.jsonl')
print({n: len(q(f'out/finetune_e4v2_evalB/{n}.jsonl') & train) for n in ('eval', 'eval_count')})
PY
```


## 4. RNGD: 관문(공식 FP8 대 우리 base_fp8) → 기준선·파인튜닝 빌드·평가

`ai/serving/rngd/README.md` 4절 순서대로 한다. 2026-10-30 실측으로 고친 내용이다.

**환경(실측).**
- RNGD는 RunPod가 아니라 **교육용 서버**다. sudo가 없고, 큰 파일(모델 폴더·`.fxb`·컴파일러 캐시)은 `/tmp` 아래에 둔다.
- 평가는 서버에서 직접 한다. 채점 정규화가 설비 마스터를 쓰므로 **제공 데이터가 서버에 있어야 한다**(`WATT_DATA_DIR`).
  저장소·제공 데이터를 서버에 두고 `uv sync --all-packages`까지 한 뒤 시작한다. 합성 데이터 폴더(`out/finetune_e2` 등)도 서버에서 같은 커밋으로 다시 만들어 해시를 확인한다.
- 빌드는 **모두 같은 옵션**이다: `fxb build <모델폴더> <출력> -tp 8 --max-model-len 8192 --concurrency 16 --compiler-cache-dir <캐시>`.
  출력 `.fxb`에는 **가중치가 없다**(약 364MB). 서빙 때 가중치 폴더를 따로 준다. 컴파일은 처음(official, cold)이 44분 57초,
  같은 아키텍처의 다른 가중치(warm, 캐시 공유)는 약 9초라 `base_fp8`·`merged_*_fp8`은 거의 바로 끝난다.
- 서빙 장치 `--devices "npu:4"`는 장치 `npu4` **한 장**이다(P3-I02, PR #22의 8B 설정과 같다).
- 서버에는 `huggingface-cli`가 따로 깔려 있지 않다. 서버에서 HF로 올릴 때(결과 JSON 등)는
  `uv run --with huggingface_hub huggingface-cli upload "$HF_REPO_ID" <폴더> <저장소 경로> --private`로 실행한다(2026-10-30 확인).

**4-A. 관문 — 양자화 스크립트가 공식 FP8과 같은 품질을 내는가.** 공식 `Qwen/Qwen3-8B-FP8`과 우리 `base_fp8`을 같은 옵션으로 빌드·평가해
strict 지표를 비교한다. **strict 도구 이름 일치율·인자 완전 일치율·스키마 유효율(합성 홀드아웃) 중 하나라도 차이가 1%p를 넘으면
파인튜닝 모델의 RNGD 비교(4-B)를 보류**하고 양자화 스크립트·검증 리포트(`base_fp8_verify.json`)부터 다시 본다.

```bash
# Pod → RNGD 서버: FP8 폴더를 HF private에 올리고 서버에서 받는다(공식본은 서버에서 HF에서 바로 받는다)
huggingface-cli upload "$HF_REPO_ID" out/base_fp8      "$RUN_ID/base_fp8"      --private
huggingface-cli upload "$HF_REPO_ID" out/merged_e2_fp8 "$RUN_ID/merged_e2_fp8" --private      # e3는 merged_e3_fp8도
# RNGD 서버에서 (큰 파일은 /tmp 아래)
T=/tmp/$USER/watt; mkdir -p $T/{models,fxb,cache}
huggingface-cli download "$HF_REPO_ID" --include "$RUN_ID/*_fp8/*" --local-dir $T/models
huggingface-cli download Qwen/Qwen3-8B-FP8 --revision 220b46e3b2180893580a4454f21f22d3ebb187d3 --local-dir $T/models/official_fp8
#   공식 FP8 revision: 220b46e3b2180893580a4454f21f22d3ebb187d3 (2-1에는 기록이 없어 저장소 최신 커밋 2025-07-26으로 확인)
for d in base_fp8 merged_e2_fp8; do (cd $T/models/$RUN_ID/$d && python3 -c "import json,hashlib,pathlib; m=json.load(open('quantize_manifest.json'))['shards']; print('$d', all(hashlib.sha256(pathlib.Path(f).read_bytes()).hexdigest()==h for f,h in m.items()))"); done
BUILD_OPTS="-tp 8 --max-model-len 8192 --concurrency 16 --compiler-cache-dir $T/cache"
fxb build $T/models/official_fp8           $T/fxb/official_fp8  $BUILD_OPTS      # cold 약 45분
fxb build $T/models/$RUN_ID/base_fp8      $T/fxb/base_fp8      $BUILD_OPTS      # warm 약 9초
fxb build $T/models/$RUN_ID/merged_e2_fp8 $T/fxb/merged_e2_fp8 $BUILD_OPTS
# 서빙(모델마다 하나씩 띄우고 평가한 뒤 내린다). 첫 인자는 가중치 폴더, --fxb는 위에서 만든 .fxb
furiosa-llm serve $T/models/<official_fp8|$RUN_ID/base_fp8|$RUN_ID/merged_e2_fp8> --fxb $T/fxb/<…>/<파일>.fxb \
  --devices "npu:4" --host 127.0.0.1 --port <포트> --served-model-name <라벨> --no-enable-prefix-caching \
  --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 \
  --default-chat-template-kwargs '{"enable_thinking": false}'
```

**prefix cache를 끄는 이유.** FXB에 `hub_repo_id`가 없어 L3 캐시 공간이 모델이 아니라 **아키텍처 기준**으로 정해진다.
같은 아키텍처의 다른 가중치(base_fp8과 병합 모델 등)가 KV를 공유할 위험이 있어 `--no-enable-prefix-caching`으로 끈다.
따라서 **RNGD 응답시간은 GPU vLLM(prefix cache 켬)과 조건이 달라 직접 비교하지 않는다.**

```bash
# RNGD 서버에서 직접 평가: 같은 서버의 서빙 주소를 쓴다(SSH 터널 불필요)
export WATT_DATA_DIR=<제공 데이터 폴더>
export EXT_LLM_BASE_URL=http://127.0.0.1:<포트>/v1 EXT_LLM_MODEL=<라벨> EXT_LLM_TEMPERATURE=0 REASONING_EFFORT=   # REASONING_EFFORT는 비운다
unset EXT_LLM_EXTRA_BODY
make llm-check
# smoke
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune_e2 --label <라벨> --limit 20 --out out/plan_accuracy/e2eval/<라벨>_smoke.json
# 전체
E=out/plan_accuracy/e2eval
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune_e2 --label official-fp8-rngd --out $E/official-fp8-rngd_synthetic.json
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune_e2 --label base-fp8-rngd     --out $E/base-fp8-rngd_synthetic.json
uv run python -m watt_ai.eval.plan_accuracy run --dataset public    --data out/finetune_e2 --label base-fp8-rngd     --out $E/base-fp8-rngd_public.json
uv run python -m watt_ai.eval.plan_accuracy compare $E/official-fp8-rngd_synthetic.json $E/base-fp8-rngd_synthetic.json --out out/plan_accuracy/gate_rngd.md
python3 - <<'PY'
import json
E = "out/plan_accuracy/e2eval"
a = json.load(open(f"{E}/official-fp8-rngd_synthetic.json"))["metrics"]["strict"]["overall"]
b = json.load(open(f"{E}/base-fp8-rngd_synthetic.json"))["metrics"]["strict"]["overall"]
diff = {k: round((b[k] - a[k]) * 100, 2) for k in ("tool_match", "args_exact", "schema_valid")}
print("strict 차이(%p, base_fp8 − 공식):", diff, "→", "보류" if any(abs(v) > 1 for v in diff.values()) else "통과")
PY
```

**4-A 결과(2026-10-30 실측, eval `f31c3740·551c8ffe`, strict 합성 홀드아웃): 통과.**

| | 도구 이름 일치 | 인자 완전 일치 | 스키마 유효 |
|---|---|---|---|
| 공식 FP8 (`official-fp8-rngd`) | 81.8% | 67.1% | 98.1% |
| 우리 base_fp8 (`base-fp8-rngd`) | 81.4% | 66.5% | 98.1% |
| 차이(%p) | −0.38 | −0.63 | 0.00 |

**4-B. (관문 통과 시) e2 파인튜닝 모델.** `merged_e2_fp8`을 띄우고 같은 방식으로 평가한다(라벨 `lora-e2-fp8-rngd`).

```bash
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune_e2 --label lora-e2-fp8-rngd --out $E/lora-e2-fp8-rngd_synthetic.json
uv run python -m watt_ai.eval.plan_accuracy run --dataset public    --data out/finetune_e2 --label lora-e2-fp8-rngd --out $E/lora-e2-fp8-rngd_public.json
```

**4-C. e3 파인튜닝 모델(3-E3 이후).** `merged_e3_fp8`을 HF에 올려 받고 위와 같이 빌드(warm 약 9초)·서빙한다. 서버에서 `out/finetune_e3`를 같은 커밋으로
만들어 해시를 확인한 뒤 세 세트를 돈다(라벨 `lora-e3-fp8-rngd`, 출력 `out/plan_accuracy/e3eval`). 비교 열인 `base-fp8-rngd`·`lora-e2-fp8-rngd`는 개수 세트만 새로 돈다(e3 개선은 같은 `eval_count`에서 e2 대비로 판정한다).

```bash
E3=out/plan_accuracy/e3eval; mkdir -p $E3
for set in synthetic public; do
  uv run python -m watt_ai.eval.plan_accuracy run --dataset $set --data out/finetune_e3 --label lora-e3-fp8-rngd --out $E3/lora-e3-fp8-rngd_$set.json
done
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --split eval_count --data out/finetune_e3 --label lora-e3-fp8-rngd --out $E3/lora-e3-fp8-rngd_count.json
# base_fp8을 띄운 뒤
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --split eval_count --data out/finetune_e3 --label base-fp8-rngd --out $E3/base-fp8-rngd_count.json
# merged_e2_fp8을 띄운 뒤
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --split eval_count --data out/finetune_e3 --label lora-e2-fp8-rngd --out $E3/lora-e2-fp8-rngd_count.json
```

**RNGD 최종 결과(2026-10-30, e2 eval, prefix cache 끔).**

| 열 | 도구 이름 일치 | 인자 완전 일치 | 스키마 유효 | 평균 / p95 응답 |
|---|---|---|---|---|
| `base-fp8-rngd` | 81.4% | 66.5% | 98.1% | 1.15s / 1.70s |
| `lora-e2-fp8-rngd` | 99.8% | 98.8% | 100.0% | 1.05s / 1.53s |

공개 20건: 스키마 유효 95%(base)·100%(lora-e2), 거부 5%(집계만 적는다. 질문 원문·모델 호출은 쓰지 않는다).

- 시간: 컴파일은 처음 약 45분(cold)·이후 약 9초(warm), 서빙 적재 5~10분, 평가는 서버에서 직접 돌려 모델당 20~40분(추정).
- 4-3 일치 확인: `summary.json`의 `render.thinking` = 서빙 `enable_thinking`, 파서 hermes, `prompt_version` 동일.

## 5. 최종 비교표

**합성·공개 표는 모든 열을 e2 eval(`f31c3740·551c8ffe`)로 통일한다**(3-E2). e3 데이터의 `eval.jsonl`·도구 목록은 e2와 바이트가 같아
e3 열(`lora-e3-*`)도 같은 표에 넣는다. 개수 표현 세트는 아래 따로 만든다. 열 순서는 `compare`에 넘기는 파일 순서다. 합성 홀드아웃과 공개 질문을 따로 만든다.
`compare` 표의 `eval 버전` 행이 모든 열에서 같아야 하고, 다르면 표 아래에 "직접 비교하지 않는다" 주의가 붙는다
(eval 버전을 기록하기 전 run은 `미기록` — e1 run이 섞였다는 뜻이다).

```bash
E=out/plan_accuracy/e2eval; E3=out/plan_accuracy/e3eval
for set in synthetic public; do
  uv run python -m watt_ai.eval.plan_accuracy compare \
    $E/base-bf16-gpu_$set.json $E/lora-e1-bf16-gpu_$set.json $E/lora-e2-bf16-gpu_$set.json $E/lora-e2-fp8-gpu_$set.json \
    $E3/lora-e3-bf16-gpu_$set.json $E3/lora-e3-fp8-gpu_$set.json \
    $E/base-fp8-rngd_$set.json $E/lora-e2-fp8-rngd_$set.json $E3/lora-e3-fp8-rngd_$set.json \
    --out out/plan_accuracy/compare_final_$set.md
done
# 개수 표현 세트(eval_count): 비교 열은 e3eval에서 새로 돈 결과
uv run python -m watt_ai.eval.plan_accuracy compare \
  $E3/base-bf16-gpu_count.json $E3/lora-e2-bf16-gpu_count.json $E3/lora-e3-bf16-gpu_count.json $E3/lora-e3-fp8-gpu_count.json \
  $E3/base-fp8-rngd_count.json $E3/lora-e2-fp8-rngd_count.json $E3/lora-e3-fp8-rngd_count.json --out out/plan_accuracy/compare_final_count.md
```

| 열 | 모델(학습 데이터) | 정밀도·장치 | eval 버전 | 읽는 법 |
|---|---|---|---|---|
| `base-bf16-gpu` | 베이스 | BF16, GPU vLLM | e2 | 출발점 |
| `lora-e1-bf16-gpu` | 병합(e1) | BF16, GPU vLLM | e2 | e1 데이터의 파인튜닝 효과. 홀드아웃 3종 회귀 확인용 |
| `lora-e2-bf16-gpu` | 병합(e2) | BF16, GPU vLLM | e2 | 파인튜닝 효과(대 base-bf16-gpu), 데이터 수정 효과(대 lora-e1-bf16-gpu) |
| `lora-e2-fp8-gpu` | 병합(e2) | FP8(우리 양자화), GPU vLLM | e2 | 양자화 손실(대 lora-e2-bf16-gpu) |
| `base-fp8-rngd` | 베이스 | FP8(우리 양자화), RNGD | e2 | RNGD 기준선(관문 4-A 통과분) |
| `lora-e2-fp8-rngd` | 병합(e2) | FP8(우리 양자화), RNGD | e2 | RNGD에서의 파인튜닝 효과(대 base-fp8-rngd). 관문 미통과면 "보류" |
| `lora-e3-bf16-gpu` | 병합(e3) | BF16, GPU vLLM | e2(= e3 `eval.jsonl`) | 개수 표현 학습이 다른 질의를 해치지 않았는가(대 lora-e2-bf16-gpu) |
| `lora-e3-fp8-gpu` | 병합(e3) | FP8(우리 양자화), GPU vLLM | e2 | e3의 양자화 손실(대 lora-e3-bf16-gpu) |
| `lora-e3-fp8-rngd` | 병합(e3) | FP8(우리 양자화), RNGD | e2 | RNGD에서의 e3 |

**count 세트 표**(`compare_final_count.md`, eval 버전 행이 `eval_count:cd236e0b·551c8ffe`로 위 표의 `f31c3740·551c8ffe`와 구분된다).
`eval_count`는 문항 meta의 `tags`로 나눠 읽는다(3-E3의 집계 스크립트): `unseen`(학습에 없는 문구 틀)·`seen`·`control`(개수 표현 없음 → 본부 이름 유지).
`shape_hidden` 문항은 본부 이름으로 답해도 펼친 설비 집합이 같아 정규화가 구별하지 못하니 `shape_visible`만 읽는다.

| 열 | 전체 (180) | `shape_visible` (103) | `unseen`·`shape_visible` (57) | `seen`·`shape_visible` (46) | `control` (27) | `shape_hidden` (50) |
|---|---|---|---|---|---|---|
| `base-bf16-gpu` | 78 | 32 | 23 | 9 | 19 | 27 |
| `lora-e2-bf16-gpu` | 70 | 11 | 5 | 6 | 27 | 32 |
| `lora-e3-bf16-gpu` | 177 | 100 | 54 | 46 | 27 | 50 |
| `lora-e3-fp8-gpu` | 179 | 102 | 56 | 46 | 27 | 50 |
| `base-fp8-rngd` | 75 | 26 | 18 | 8 | 21 | 28 |
| `lora-e2-fp8-rngd` | 71 | 6 | 2 | 4 | 27 | 38 |
| `lora-e3-fp8-rngd` | 178 | 101 | 55 | 46 | 27 | 50 |

(칸 값 = strict 인자 완전 일치 건수, 괄호는 문항 수. 2026-10-30 실측. e3 개선 판정은 같은 장치의 e2 열 대비: `lora-e3-bf16-gpu` 대 `lora-e2-bf16-gpu`, `lora-e3-fp8-rngd` 대 `lora-e2-fp8-rngd`.)

- 판정: `shape_visible`이 e2 11 → e3 100(GPU BF16), e2 6 → e3 101(RNGD)로 올랐다. 처음 보는 문구(`unseen`)도 54~56/57.
  `control`은 e2·e3 모든 열 27/27로 과적용이 없다. e2는 개수 표현을 본부 이름으로 답해 베이스보다도 낮다(e2 학습이 본부 이름을 강화한 결과).

**합성 홀드아웃·공개 20건 e3 결과(2026-10-30, strict, eval `f31c3740·551c8ffe`).**

| 열 | 도구 이름 일치 | 인자 완전 일치 | 스키마 유효 | 평균 / p95 응답 | 공개 20 스키마 유효(설계에 참고한 값) |
|---|---|---|---|---|---|
| `lora-e2-bf16-gpu` | 99.5% | 98.0% | 99.9% | 0.64s / 1.09s (H100 PCIe) | 100% |
| `lora-e2-fp8-gpu` | 99.4% | 98.1% | 100.0% | 0.46s / 0.77s (H100 PCIe) | 95% |
| `lora-e2-fp8-rngd` | 99.8% | 98.8% | 100.0% | 1.05s / 1.53s | 100% |
| `lora-e3-bf16-gpu` | 98.0% | 94.6% | 99.9% | 0.42s / 0.72s (H100 SXM) | 95% |
| `lora-e3-fp8-gpu` | 98.75% | 94.5% | 100.0% | 0.33s / 0.56s (H100 SXM) | 95% |
| `lora-e3-fp8-rngd` | 98.75% | 95.0% | 99.9% | 1.05s / 1.53s | 95% |

- 공개 20건 거부 비율은 e3 세 열 모두 5%. 공개 스키마 무효 1건은 e3 세 열이 같은 문항으로, 데이터에 없는 설비를 존재하지 않는 ID로 바꾼 호출이다(e2 0건).
  공개 20건 중 7건에서 e2와 e3의 도구·설비 ID 개수가 다르다(집계만 적는다).
- **e3는 합성 홀드아웃에서 e2보다 떨어졌다**(인자 −3.4%p GPU BF16, −3.8%p RNGD). 홀드아웃 template 그룹 인자 일치가 e2 96.2%(GPU)·97.9%(RNGD) →
  e3 89.8%·90.6%이고, 회귀 35건 중 31건이 `mo_best_month`·`cf_rank`·`gen_daily_avg`·`wx_basic`·`smp_peak`에서 나왔다. 원인 세 가지:
  1. `get_monthly_series.aggregation="mean"`을 넣은 예측 13건(e2 3건). 채점 규칙 문제일 수 있다(norm_v2 후보, 확인 대기).
  2. N기 339건이 다른 도구 샘플을 **대체**했다(학습 크기 4000 고정). weather −46, smp −38, refuse −32, list_facilities −29건.
  3. 도구 설명 겹침(`cf_rank`, `wx_basic` 11건).
- 응답시간: e3 GPU는 H100 SXM에서 쟀고 e2는 H100 PCIe라 직접 비교하지 않는다. RNGD는 e2·e3가 같은 수준(prefix cache 끔). `merged_e3_fp8` 빌드는 warm 약 9초.
- e4 보강 후보: 없는 설비 거부 샘플(`refuse(item_not_in_data)`), 개수 표현 없는 그룹 이름 유지 샘플, N기 샘플은 다른 도구를 대체하지 않고 **추가**하는 방식.

- e2 데이터 수정은 e1 홀드아웃 결과를 보고 정했다. `lora-e2-*`의 홀드아웃 점수는 낙관적으로 읽고 공개 질문 결과와 함께 본다(경위 노트).
- e1 eval(`0afae06e·1726dd3e`)로 잰 e1 결과(`lora-bf16-gpu`·`lora-fp8-gpu`)는 경위 노트에만 남긴다.

관문 결과(`gate_rngd.md`, `official-fp8-rngd` 대 `base-fp8-rngd`)는 판정에 쓴 eval 버전과 함께 최종표 아래에 따로 붙인다.

### 5-2. e4·비중국 모델 비교표 (plan_v2 eval, 2026-11-01)

위 표(e2 eval `f31c3740`)와 **eval 버전이 달라 같은 표에 섞지 않는다.** 질문·정답은 같고(`messages[1:]`·`meta` 비교로 확인) system 프롬프트만 다르다
(e3까지 plan_v0, 이 절은 plan_v1~v2). 프롬프트 효과와 학습 효과를 가르려고 e3 모델에 프롬프트만 바꿔 쟀다(학습 없음, 제출 구성 아님).
합성 홀드아웃 800건, strict. 장치 표기: RNGD = FP8(우리 양자화), GPU = BF16 vLLM(H100 SXM).

| 열 | 모델 | 장치 | 프롬프트 | eval 버전 | 도구 이름 | 인자 완전 | 스키마 유효 | 평균 / p95 | 공개 20 스키마 유효(설계에 참고한 값) |
|---|---|---|---|---|---|---|---|---|---|
| `lora-e3-fp8-rngd` | e3 | RNGD | plan_v0 | `f31c3740` | 98.8% | 95.0% | 99.9% | 1.05s / 1.53s | 95% |
| `lora-e3-fp8-rngd-planv1` | e3 | RNGD | plan_v1 | `2794c301` | 97.6% | 93.5% | 99.9% | 1.08s / 1.57s | 95% |
| `lora-e3-fp8-rngd-planv2` | e3 | RNGD | plan_v2 | `8da3da99` | 97.6% | 96.0% | 99.9% | 1.08s / 1.56s | 100% |
| `lora-e4-fp8-rngd` | **e4** | RNGD | plan_v2 | `8da3da99` | 98.2% | 96.9% | 99.6% | 1.08s / 1.56s | 100% |
| `mistral-lora-bf16-gpu` | **Mistral-Nemo LoRA** | GPU | plan_v2 | `8da3da99` | 98.9% | 98.1% | 99.9% | 0.59s / 1.01s | 100% |

도구별(인자 / 이름 일치, 위와 같은 800건): 조건부 순위 `get_daily_ranking`과 SMP 극값 `get_smp`가 갈린다.

| 열 | `get_daily_ranking` (n=69) | `get_smp` (n=68) | `get_monthly_series` (n=62) |
|---|---|---|---|
| `lora-e3-fp8-rngd` (plan_v0) | 97.1% / 100% | 88.2% / 100% | 77.4% / 100% |
| `lora-e3-fp8-rngd-planv1` | 98.6% / 98.6% | 88.2% / 98.5% | 41.9% / 79.0% |
| `lora-e3-fp8-rngd-planv2` | 92.8% / 92.8% | 79.4% / 83.8% | 91.9% / 100% |
| `lora-e4-fp8-rngd` | 82.6% / 82.6% | 94.1% / 97.1% | 85.5% / 100% |
| `mistral-lora-bf16-gpu` | 94.2% / 95.7% | 100% / 100% | 100% / 100% |

**공개 20건 수치는 "설계에 참고한 값"이다**(DEC-20261101-01 조건 4). e3 평가의 공개 20건 집계를 보고 e4 학습 데이터(없는 설비 거부 샘플)를 바꿨으므로 깨끗한 일반화 지표가 아니다. 일반화 근거는 홀드아웃 템플릿(`template` 행)·독립 평가셋 evalB·개수 표현 변형으로 제시한다.

독립 평가셋 evalB(`--eval-seed 20261101`, 홀드아웃·학습 샘플 고정, 학습 문장과 겹침 0 확인), 800건 / 개수 표현 180건 인자 일치:

| 열 | 도구 이름 | 인자 완전 | 스키마 유효 | 개수 표현 180 인자 |
|---|---|---|---|---|
| `lora-e4-fp8-rngd` (plan_v2) | 98.2% | 96.5% | 99.2% | 99.4% |
| `lora-e4-fp8-rngd` (plan_v3, 폐기) | 98.4% | 97.1% | 99.6% | 100% |
| `mistral-lora-bf16-gpu` (plan_v2) | 99.0% | 97.9% | 100% | 100% |

개수 표현 세트(`eval_count`, 인자 완전 일치, 180건): e3 plan_v0 178건(`cd236e0b`), e3 plan_v1·v2 180건, e4 177건(98.3%), Mistral 180건.

읽는 법과 한계:
- 기존 800건은 plan_v2를 만들면서 한 번 본 셋이라 낙관적이다. evalB로 e4는 96.9% → 96.5%, Mistral은 98.1% → 97.9%로 거의 같아 큰 편향은 보이지 않는다.
- **Mistral과 Qwen e4는 장치·정밀도가 달라(GPU BF16 대 RNGD FP8) 모델 우열로 단정하지 않는다.** 비중국 모델로 파인튜닝까지 가능하다는 근거로 쓰고, 응답시간은 장치가 달라 직접 비교하지 않는다.
- plan_v3(조건부 순위 규칙 1줄 추가)는 e4에서 `get_daily_ranking` +5~6건, `get_smp` −4~5건으로 두 평가셋에서 같은 방향이라 폐기했다. 순위 약점은 학습 데이터로 풀어야 한다(조건부 순위 학습 샘플 68건 대 조건부 집계 440건).
- Mistral 베이스(LoRA 전)는 합성 인자 일치 12.8%, 574/800건이 도구를 부르지 않았다. 열은 `nonchinese/` 결과에 있으나 위 표와 프롬프트·장치가 같아 비교할 수 있다.
- e4 학습 샘플 구성: 본체 4000 + N기 339 + 이름 유지 200 + 없는 설비 거부 200 = 4739. Mistral 학습 데이터는 같은 샘플을 Mistral 형식으로 다시 렌더링한 것이다.

## 6. (확장) 비중국 모델 베이스 비교 — RunPod GPU BF16

P3-A01 본 경로(Qwen3-8B)와 별개다. **베이스만** 평가해 품질표에 열을 더한다(학습·병합·양자화는 하지 않는다). 서버와 `EXT_LLM_MODEL`, 모델 프로필(`--profile`)만 바꾼다.
모델 프로필(`ai/finetune/models/<이름>.toml`)이 요청 `chat_template_kwargs`(thinking 키·`date_string` 등)와 본문 대체 파싱 형식을 정한다.
프로필이 없는 모델(Mistral·EXAONE)은 `--profile`을 빼면 Qwen3 값(hermes 파싱, `enable_thinking`)으로 잰다. 프로필의 `unverified` 항목은 smoke 전에 확인한다.
평가 세트는 모델 중립이다: 합성 홀드아웃은 `eval.jsonl`의 `messages`(system·user)와 `tools.json`을 OpenAI `tools`로 보내고, 채팅 템플릿은 서버가 모델 것으로 렌더링한다.

후보는 RNGD에 미리 만든 FXB(SDK 2026.4 세대)가 있는 비중국 모델로 고른다(RNGD 성능표까지 이어 갈 수 있게).
RNGD에서 이어 볼 후보는 **EXAONE 4.0 32B FP8**(furiosa-ai 사전 컴파일본)이다. 파인튜닝 없이 **베이스 비교만** 한다.

| 라벨 | 모델(HF) | 크기·BF16 용량 | 라이선스 | RNGD 아티팩트(furiosa-ai) | GPU 메모리 |
|---|---|---|---|---|---|
| `llama31-8b-bf16-gpu` | `meta-llama/Llama-3.1-8B-Instruct` | 8B · 약 16GB | Llama 3.1 Community(**gated**: HF에서 접근 승인 필요) | `Meta-Llama-3.1-8B-Instruct-FP8-dynamic` | 40GB 이상 |
| `mistral-nemo-12b-bf16-gpu` | `mistralai/Mistral-Nemo-Instruct-2407` | 12B · 약 25GB | Apache-2.0 | `Mistral-Nemo-Instruct-2407-FP8` | 40GB 이상 |
| `exaone4-32b-bf16-gpu` | `LGAI-EXAONE/EXAONE-4.0-32B` | 32B · 약 64GB | EXAONE AI Model License(비상업). PoC 비교용으로만 쓰고, 채택 전에 라이선스를 확인한다 | `EXAONE-4.0-32B-FP8`(4장) | **80GB**(A100 80GB·H100). 40GB GPU면 이 열은 "미측정" |

공통 순서(모델마다 서버를 띄우고 → smoke → 전체 → 서버를 내린다. 동시에 둘을 띄우지 않는다):

```bash
export EXT_LLM_BASE_URL=http://127.0.0.1:8000/v1 EXT_LLM_TEMPERATURE=0
unset EXT_LLM_EXTRA_BODY                                 # thinking 키는 클라이언트가 학습 데이터 값(false)으로 넣는다. 모르는 템플릿은 무시
run_eval() {  # $1 = 라벨, $2 = 파일 접두어, $3 = 모델 프로필(선택)
  local p=(); [ -n "$3" ] && p=(--profile "$3")
  uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune_e2 --label "$1" "${p[@]}" --limit 20 --out "out/plan_accuracy/e2eval/$2_smoke.json" &&
  uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune_e2 --label "$1" "${p[@]}" --out "out/plan_accuracy/e2eval/$2_synthetic.json" &&
  uv run python -m watt_ai.eval.plan_accuracy run --dataset public    --data out/finetune_e2 --label "$1" "${p[@]}" --out "out/plan_accuracy/e2eval/$2_public.json"
}
```

smoke 결과를 보고 전체 평가로 넘어갈지 정한다. 위 함수는 smoke가 끝나면 바로 다음 단계로 가므로, 처음 한 모델은 smoke 줄만 따로 돌려 확인해도 된다.

**6-1. Llama-3.1-8B-Instruct**

```bash
vllm serve meta-llama/Llama-3.1-8B-Instruct --revision <커밋> --host 127.0.0.1 --port 8000 \
  --served-model-name llama31-8b --max-model-len 16384 \
  --enable-auto-tool-choice --tool-call-parser llama3_json &
export EXT_LLM_MODEL=llama31-8b
run_eval llama31-8b-bf16-gpu llama31_8b_bf16_gpu llama31-8b
```

- 모델 내장 템플릿을 쓴다. smoke에서 `none`이 많으면 vLLM과 같은 버전 태그의 `examples/tool_chat_template_llama3.1_json.jinja`를
  `--chat-template`으로 주고 다시 잰다. 어느 템플릿을 썼는지 기록한다.
- reasoning 모델이 아니라 `--reasoning-parser`를 주지 않는다.

**6-2. Mistral-Nemo-Instruct-2407 (12B)**

```bash
vllm serve mistralai/Mistral-Nemo-Instruct-2407 --revision <커밋> --host 127.0.0.1 --port 8000 \
  --served-model-name mistral-nemo-12b --max-model-len 16384 \
  --tokenizer-mode mistral --config-format mistral --load-format mistral \
  --enable-auto-tool-choice --tool-call-parser mistral &
export EXT_LLM_MODEL=mistral-nemo-12b
run_eval mistral-nemo-12b-bf16-gpu mistral_nemo_12b_bf16_gpu
```

- `--tokenizer-mode mistral`은 HF 채팅 템플릿 대신 mistral_common으로 렌더링한다. smoke에서 `error`(HTTP 400)가 나오면
  요청의 `chat_template_kwargs`를 거부한 것일 수 있다. 이때는 위 세 `mistral` 옵션을 빼고(HF 토크나이저·템플릿) 다시 띄운다. 어느 쪽으로 쟀는지 기록한다.

**6-3. EXAONE-4.0-32B (80GB GPU에서만)**

```bash
vllm serve LGAI-EXAONE/EXAONE-4.0-32B --revision <커밋> --host 127.0.0.1 --port 8000 \
  --served-model-name exaone4-32b --max-model-len 16384 --gpu-memory-utilization 0.92 \
  --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser deepseek_r1 &
export EXT_LLM_MODEL=exaone4-32b
run_eval exaone4-32b-bf16-gpu exaone4_32b_bf16_gpu
```

- 도구 호출 형식은 Qwen3과 같은 hermes(`<tool_call>`)이고 `enable_thinking`(기본 꺼짐)도 같다. 그래서 lenient 기준이 Qwen3처럼 의미를 갖는다.
- reasoning 파서는 모델 카드 기준 `deepseek_r1`이다. RNGD furiosa-llm은 `exaone4`를 쓴다(`ai/serving/rngd/README.md` 1절).
  `vllm serve --help`에 `exaone4`가 있으면 그것을 쓰고 기록한다. thinking을 끄므로 두 파서의 차이는 작을 것으로 예상하지만 확인하지 않았다.
- transformers 4.54·vLLM 0.10 이상이 필요하다(`Exaone4ForCausalLM`).

**판단 기준(smoke)**

- `parse_sources`: `tool_calls`가 대부분이어야 한다. **Llama·Mistral은 hermes 형식이 아니라서 본문 대체 파싱(lenient)이 동작하지 않는다.**
  그래서 이 두 모델은 strict와 lenient가 같고, 파서 실패는 `content`가 아니라 `none`으로 셈된다. `none`이 20건 중 몇 건 이상이면 템플릿·파서를 먼저 의심한다.
- run JSON에는 문항별 원문 응답이 남지 않는다. `none`의 원인을 볼 때는 같은 서버에 `curl`로 한 문항을 직접 보내 `message.content`를 본다.

**시간·디스크(추정).** 다운로드 약 105GB(16 + 25 + 64GB)로, Pod 볼륨은 150GB 이상을 잡는다. 서버 적재는 3~10분이다.
합성 800문항은 8B 7~20분, 12B 10~25분, 32B 20~45분, 공개 질문은 각 1~2분이다. EXAONE까지 포함하면 약 2~3시간이다.

**기록.** run JSON에는 서버 옵션이 남지 않는다. 그래서 모델마다 `vllm --version`과 serve 명령 전체(주소 제외)를
`out/plan_accuracy/e2eval/<접두어>.serve.txt`로 저장해 같이 올린다. 품질표는 3-E2의 `base-bf16-gpu`(e2 eval) 파일 뒤에 이어 붙인다:

```bash
for set in synthetic public; do
  uv run python -m watt_ai.eval.plan_accuracy compare \
    out/plan_accuracy/e2eval/base-bf16-gpu_$set.json out/plan_accuracy/e2eval/llama31_8b_bf16_gpu_$set.json \
    out/plan_accuracy/e2eval/mistral_nemo_12b_bf16_gpu_$set.json out/plan_accuracy/e2eval/exaone4_32b_bf16_gpu_$set.json \
    --out out/plan_accuracy/compare_models_$set.md
done
```

**6-4. (비중국 모델 학습 시) 학습 데이터 다시 렌더링.** 평가 세트는 모델 중립(`out/finetune_e2`, 3-E2)이라 그대로 쓰고, 학습 입력만 모델 템플릿으로 다시 만든다.
질문·정답 호출·홀드아웃·누출 검사는 원본과 같다. 템플릿이 호출 여러 개를 표현하지 못하는 모델(Llama 3.1)은 다중 호출 샘플을 빼고 `summary.json`의 `rerendered_from.skipped_multi_call`에 건수를 남긴다.

```bash
uv run --with "transformers==4.53.2" python -m watt_ai.ext.finetune.rerender --data out/finetune_e2 --profile llama31-8b \
  --revision <커밋> --out out/finetune_e2_llama31-8b
/workspace/venv-train/bin/python ai/finetune/train_lora.py --data out/finetune_e2_llama31-8b --base meta-llama/Llama-3.1-8B-Instruct \
  --revision <커밋> --out out/lora_llama31_e1 --epochs 1 --check-only     # 템플릿 대조는 summary.json render 값으로
```

**6-4. Mistral-Nemo 12B LoRA (e4v2 데이터, GPU BF16 서빙).** 비중국 대체 모델로 파인튜닝까지 마친 열이다. RNGD 서빙은 하지 않는다
(`furiosa-llm`의 `--tool-call-parser`에 `mistral`이 없고, 서버 FXB는 정적 활성값 FP8이라 우리 `quantize_fp8.py`와 형식이 다르다).

후보 선정 경과(2026-11-01 기준 실측·확인):

| 후보 | 결과 |
|---|---|
| Mistral-Nemo 12B | 베이스는 도구를 부르지 않고 직접 답한다(합성 800건 중 574건 도구 호출 없음, 인자 일치 12.8%). 파서는 HF 형식에서 정상(`tool_calls` 226건). LoRA로 해결 → 채택 |
| Llama 3.1 8B | 계정 `2weeks0`가 meta-llama 접근 승인 없음(403). 템플릿이 호출 1개만 표현해 다중 호출 샘플(합성 800건 중 약 65건)이 학습에서 빠짐 → 보류 |
| Gemma 4 | 서버 사전 빌드는 31B(FP8-block)뿐, NPU 4장. 학습이 이번 납기에 맞지 않음 → 베이스 비교용 후보로만 남김 |
| EXAONE 4.x, gpt-oss, Solar | 크기·라이선스·프로필 부재로 제외 |

학습·평가 조건:

```bash
# 모든 명령은 RunPod GPU Pod(H100 SXM 80GB). 데이터: out/finetune_e4v2(plan_v2, 해시는 3-E4)
uv run --with transformers --with jinja2 python -m watt_ai.ext.finetune.rerender --data out/finetune_e4v2 \
  --profile mistral-nemo-12b --tokenizer mistralai/Mistral-Nemo-Instruct-2407 --out out/finetune_e4v2_mistral
/workspace/venv-train/bin/python ai/finetune/train_lora.py --data out/finetune_e4v2_mistral \
  --base mistralai/Mistral-Nemo-Instruct-2407 --base-id mistralai/Mistral-Nemo-Instruct-2407 --out out/lora_mistral --epochs 1
/workspace/venv-train/bin/python ai/finetune/merge.py --base mistralai/Mistral-Nemo-Instruct-2407 --adapter out/lora_mistral/adapter --out out/merged_mistral
/workspace/venv-serve/bin/vllm serve out/merged_mistral --host 127.0.0.1 --port 8000 --served-model-name mistral-lora \
  --max-model-len 16384 --enable-auto-tool-choice --tool-call-parser mistral
# 평가: --data out/finetune_e4v2 --profile mistral-nemo-12b (합성·eval_count·public), 독립셋은 --eval-seed로 만든 out/finetune_e4v2_evalB
```

- 학습: 1 epoch 297스텝(배치 4×누적 4, lr 1e-4, LoRA r16), **1시간 47분 58초**(H100 SXM). 학습 손실 평균 0.0088, 홀드아웃 평가 손실 0.0089(teacher forcing, 토큰 정확도 99.77%).
- **BOS 두 개 문제(수정 완료, 9d29bf3):** Mistral 템플릿이 `<s>`를 이미 넣는데 TRL이 BOS를 한 번 더 붙여 `<s><s>…`가 되었다. 프롬프트 마스킹 점검이 한 토큰 어긋남으로 학습 전에 잡았다.
  학습기에 넣기 직전에만 문자열 BOS를 빼도록 `checks.trainer_prompt`를 추가했다(BOS 없는 Qwen은 그대로).
- 환경 주의: `/workspace` 디스크 한도(140G)에 걸려 첫 학습이 조용히 종료 코드 1로 끝났다(`Disk quota exceeded`). 병합본(약 25GB)을 만들기 전에 40GB 이상 확보한다.

결과(strict, GPU BF16 vLLM, 평균 0.59초 / p95 1.01초):

| 평가셋 | 도구 이름 일치 | 인자 완전 일치 | 스키마 유효 |
|---|---|---|---|
| 합성 홀드아웃 800(기존) | 98.9% | 98.1% | 99.9% |
| 독립셋 evalB 800(`--eval-seed 20261101`) | 99.0% | 97.9% | 100% |
| 개수 표현 180 | 100% | 100% | 100% |
| 공개 20 | — | — | 100%(거부 비율 5%) |

도구별(기존 800, 인자 / 이름): `get_daily_ranking` 94.2 / 95.7(오류 3건이 `get_conditional_summary`로 감), `get_smp` 100, `get_monthly_series` 100, `refuse` 98.0 / 98.7
(`period_out_of_range` 2건 미거부: 2026년 4분기, 2023년 상반기). 홀드아웃 요소별: template 97.9%, alias 99.0%, template+alias 97.1%.

읽는 법: Qwen e4(RNGD FP8, 합성 96.9%·evalB 96.5%)보다 1%p 안팎 높지만 정밀도·서빙 환경이 달라 모델 우열로 단정하지 않는다.
비중국 모델로 파인튜닝까지 가능하다는 근거로 쓴다. 한계: 조건부 순위 일부 오인, 기간 부분 겹침 질의의 거부 판단.

**6-5. 한계와 남은 일 (2026-11-01 기준).**

- **end-to-end(`run_public`)는 파인튜닝 모델로 측정하지 못했다.** 위 표는 모두 도구 계획 정확도(`plan_accuracy`)다. 로드맵 배점(공개 수치 정확도, 근거 인용, 한계 명시, 스키마 1차 통과, 응답시간)은 최종 답 기준이라 별개 측정이 필요하다.
- 이유: `origin/main`(e07e1b9)의 `ai/src/watt_ai/core/`에 `pipeline.py`·`planning/base.py`는 있으나 **LLM 도구 계획기(`planning/llm.py`)와 LLM 클라이언트(`llm/client.py`)가 없다.**
  지금 `run_public`을 돌리면 규칙 해석기로 답이 나와 우리 모델이 쓰이지 않는다(P1-A03 담당 영역, 채점 경로 변경).
- 연결할 때의 조건: 계획 프롬프트는 학습에 쓴 것과 **같은 문자열**이어야 한다(`plan_prompt(rows, supported, "plan_v2")`. `CURRENT_PLAN`은 아직 `plan_v0`). 호출 형식은 OpenAI `tools`,
  모델은 vLLM `--tool-call-parser mistral`로 서빙한 `mistral-lora`(어댑터 `p3a01-20261029-8affd65/lora_mistral_adapter`). 채점 환경 변수는 `LLM_BASE_URL`·`LLM_MODEL`·`LLM_API_KEY`·`LLM_TEMPERATURE`(`core/config.py`).
- 병합 충돌: 이 브랜치와 `origin/main` 사이에서 확인된 충돌은 `docs/decisions/README.md` 한 곳(`merge-tree` 기준, 실제 병합은 해 보지 않음).
- 약점으로 남긴 것: 조건부 순위(`get_daily_ranking`) Mistral 94%·Qwen e4 83%, 기간 부분 겹침 질의의 거부 판단. 보강안(e5)은 조건부 순위 학습 템플릿을 늘리되 `rk_conditional`은 홀드아웃으로 유지하고, 순위가 늘 때 SMP 샘플이 밀리지 않게 함께 늘린다. 실행하지 않았다.

- **rule-auditor 점검(2026-11-01, 읽기 전용, 위반 0·의심 4):** (S1) 멘토 허용(2026-11-01, 조건 4개): [DEC-20261101-01](../../docs/decisions/DEC-20261101-01-없는-설비-거부-합성샘플-허용.md)(승인). 조건 3(누출 검사 최대 유사도): `summary.json` 기록값 0.76, passed True(기준 0.8 미만, 생성 시 검사). (S2) `gh_*`·`kn_*` 문장이 공개 질문에 가까울 수 있음 — 유사도 필터 임계값 0.8, 손 계산 추정 0.73~0.76이라 실측이 필요하다:
  `python3 -c "import json; from watt_ai.eval.leakage_synthetic import audit_synthetic_questions as a; q=[json.loads(l)['messages'][1]['content'] for l in open('out/finetune_e4v2/train.jsonl')]; p=[json.loads(l) for l in open('<공개 질문 jsonl>')]; r=a(q,p); print(r['max_similarity'], r['passed'])"`
  (결과: 최대 유사도 0.76, passed True — 2026-11-01 `summary.json` 기록값, 별도 재실행은 하지 않음). (S3) `gh_*`의 `refuse.requested`에 "상위 5일" 같은 숫자가 든 자유 문장이 학습 라벨로 들어가 있다. 현재 `origin/main`의 `core/`는 이 값을 읽지 않지만,
  LLM 계획기를 연결하면 `requested`가 `figures`·`answer_summary`로 흘러가지 않도록 막아야 한다(규칙 1). 학습 라벨을 바꾸면 e4v2 해시를 재현할 수 없어 생성 코드는 그대로 두었다.
  (S4) `extras.py` 테스트는 `test_finetune_extras.py`로 분리했다. (프로필) Mistral `unverified` 중 서빙 파서·GPU 메모리는 실측으로 확인되어 뺐다.

## 산출물 저장

**기본(제안안): MinIO + HF private.** MinIO 키는 기존 규칙(`raw/<원천>/<run_id>/…`)에 맞춘 제안이며 인프라 확인 후 확정한다.

| 산출물 | 위치 |
|---|---|
| 생성 데이터 `summary.json`, `preflight.json`, `manifest.json`, 어댑터 사본 | MinIO `raw/finetune/$RUN_ID/` |
| run JSON, `compare_*.md`, `llm_check` 출력 | MinIO `reports/plan_accuracy/$RUN_ID/` |
| 어댑터, 병합본(safetensors + `merge_manifest.json`), FP8(`base_fp8`·`merged_e1_fp8` + `quantize_manifest.json`), FXB | HF private `$HF_REPO_ID` (아래 폴더 구성과 같음) |
| `base_fp8_verify.json`(양자화 스크립트 검증 리포트) | MinIO `reports/plan_accuracy/$RUN_ID/` 또는 HF `$RUN_ID/plan_accuracy/` |

**대체 경로: Pod에서 MinIO에 닿지 않으면 HF private 저장소 하나에 모두 둔다.** 토큰·저장소 이름은 환경변수로만 넘긴다.

```bash
export HF_TOKEN=<쓰기 토큰> HF_REPO_ID=<조직>/<저장소>        # 셸·.env에만. 명령·문서에 값을 쓰지 않는다
python ai/finetune/adapter_meta.py out/lora_e1/adapter --base-id Qwen/Qwen3-8B  # 수정 전 학습분(e1)만: 로컬 경로 메타데이터 → HF id
huggingface-cli upload "$HF_REPO_ID" out/lora_e1/adapter  "$RUN_ID/adapter"  --private
huggingface-cli upload "$HF_REPO_ID" out/merged_e1        "$RUN_ID/merged"   --private
huggingface-cli upload "$HF_REPO_ID" out/base_fp8         "$RUN_ID/base_fp8"      --private
huggingface-cli upload "$HF_REPO_ID" out/merged_e1_fp8    "$RUN_ID/merged_e1_fp8" --private
huggingface-cli upload "$HF_REPO_ID" out/plan_accuracy    "$RUN_ID/plan_accuracy" --private
huggingface-cli upload "$HF_REPO_ID" out/lora_e1 "$RUN_ID/lora_meta" --include "preflight.json" --include "manifest.json" --private
huggingface-cli upload "$HF_REPO_ID" out/finetune "$RUN_ID/data" --include "summary.json" --private

# e2(3-E2): RUN_ID는 e1과 공유한다(같은 export 값). 폴더 이름이 e1과 겹치지 않게 _e2를 붙인다
huggingface-cli upload "$HF_REPO_ID" out/lora_e2/adapter  "$RUN_ID/adapter_e2"       --private   # base_model은 학습 때 HF id로 기록됨
huggingface-cli upload "$HF_REPO_ID" out/merged_e2_fp8    "$RUN_ID/merged_e2_fp8"    --private
huggingface-cli upload "$HF_REPO_ID" out/lora_e2 "$RUN_ID/lora_meta_e2" --include "preflight.json" --include "manifest.json" --private
huggingface-cli upload "$HF_REPO_ID" out/finetune_e2 "$RUN_ID/data_e2" --include "summary.json" --private
huggingface-cli upload "$HF_REPO_ID" out/plan_accuracy    "$RUN_ID/plan_accuracy" --private   # e2eval/·compare_gpu_*.md 포함(e1 파일과 이름 안 겹침)

# e3(3-E3): 같은 방식, 폴더 이름에 _e3. 데이터는 eval_count 구성이 든 summary.json만 올린다
huggingface-cli upload "$HF_REPO_ID" out/lora_e3/adapter  "$RUN_ID/adapter_e3"       --private
huggingface-cli upload "$HF_REPO_ID" out/merged_e3_fp8    "$RUN_ID/merged_e3_fp8"    --private
git rev-parse HEAD > out/lora_e3/code_commit.txt                                        # e3 코드 커밋(RUN_ID의 8affd65와 다르다는 기록). Pod 체크아웃이 <e3 커밋>인지 확인
huggingface-cli upload "$HF_REPO_ID" out/lora_e3 "$RUN_ID/lora_meta_e3" --include "preflight.json" --include "manifest.json" --include "code_commit.txt" --private
huggingface-cli upload "$HF_REPO_ID" out/finetune_e3 "$RUN_ID/data_e3" --include "summary.json" --private
huggingface-cli upload "$HF_REPO_ID" out/plan_accuracy    "$RUN_ID/plan_accuracy" --private   # e3eval/·compare_e3_*·compare_final_*.md 포함
```

- 저장소 폴더 구성: `<RUN_ID>/{adapter,merged,base_fp8,merged_e1_fp8,plan_accuracy,lora_meta,data}/`. 학습 데이터 원본(`train/eval.jsonl`)은 같은 커밋·시드로 다시 만들 수 있으므로 올리지 않는다(해시만 기록).
- `huggingface_hub` 새 CLI면 `huggingface-cli upload` 대신 `hf upload`(인자 같음). 저장소가 없으면 `--private`로 새로 만든다.
- 공개 질문 문장이 들어 있는 public run JSON도 private 저장소에만 둔다.

### Mistral-Nemo LoRA 병합본 업로드 기록 (P3-A01, 2026-11-01)

P3-I04(GPU vLLM 서빙)가 받아 쓰는 병합본이다. 저장소는 `$HF_REPO_ID`(팀 HF private, P3 phase 문서의 P3-I04 행과 같음), `RUN_ID=p3a01-20261029-8affd65`.

| 산출물 | 저장소 경로 | 상태 |
|---|---|---|
| 병합본 BF16(샤드 5개 + tokenizer·config·`merge_manifest.json`, 13개 파일, 24,495,607,104바이트) | `$RUN_ID/merged_mistral/` | 업로드 완료(2026-11-01) |
| 평가 run JSON 8개(합성 800·개수 표현 180·공개 20·독립셋 evalB·재병합 재현) | `$RUN_ID/mistral_eval_1101/` | 업로드 완료(2026-11-01) |
| 어댑터(`out/lora_mistral/adapter`, 약 175MB) | `$RUN_ID/lora_mistral_adapter/` | 업로드 완료(2026-11-01) |

```bash
# RunPod GPU Pod. HF_TOKEN·HF_REPO_ID는 셸에만. 캐시는 /workspace 디스크 한도를 피해 /tmp에 둔다
HF_HOME=/tmp/hf_tmp python -c "import os; from huggingface_hub import HfApi; HfApi().upload_folder(repo_id=os.environ['HF_REPO_ID'], folder_path='out/merged_mistral', path_in_repo='p3a01-20261029-8affd65/merged_mistral')"
```

- **재병합본이다.** 업로드한 파일은 같은 날 `out/lora_mistral/adapter` + `mistralai/Mistral-Nemo-Instruct-2407`로 `merge.py`를 다시 돌려 만든 것이다(6-4 병합 명령과 같음).
  재병합본으로 합성 800건을 다시 평가해 6-4 결과와 같음을 확인했다(인자 98.1%, 도구 이름 98.9%, 도구별·혼동표·오류 문항 동일). 처음 병합본의 해시는 남기지 않아 **바이트 일치는 확인하지 못했다.**
- 샤드 sha256(`merge_manifest.json`의 `shards`)과 크기:

| 파일 | sha256 | 바이트 |
|---|---|---|
| `model-00001-of-00005.safetensors` | `4ce1962e2fd80c41fe907c5b6ee57f9b582abf5e4f6a65a32f4147988f156bdd` | 4,865,522,496 |
| `model-00002-of-00005.safetensors` | `41b24c39ed77242cde666fdd7bd76d934d1a0169a252a8ab5fe152120e3be8b7` | 4,907,529,424 |
| `model-00003-of-00005.safetensors` | `be1b0cdcd32c779f25137b03321686ed72dfe2295645e379a449416d26204e60` | 4,907,529,456 |
| `model-00004-of-00005.safetensors` | `6748f91da5857107c68bc0a58430b803d5ee41fbda5003853b80128cbadb8c46` | 4,907,529,456 |
| `model-00005-of-00005.safetensors` | `c00345f35a49b07415a1b75e3b5393a370778af311dc9a0b1c08a7122e99b9ea` | 4,907,496,272 |

받은 뒤 확인(서빙 전에, `True`여야 한다):

```bash
cd merged_mistral && python3 -c "import json,hashlib,pathlib; m=json.load(open('merge_manifest.json'))['shards']; print(all(hashlib.sha256(pathlib.Path(f).read_bytes()).hexdigest()==h for f,h in m.items()))"
```
