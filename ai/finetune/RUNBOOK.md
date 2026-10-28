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

- 가상환경을 둘로 나눈다: 서빙용(vLLM) / 학습용(`pip install -r ai/finetune/requirements.txt`). torch 버전이 서로 다를 수 있다.
- GPU: 40GB 이상(A100 40/80GB, L40S, H100). 서빙과 학습은 같은 GPU에서 순서대로 한다(동시에 띄우지 않는다).
- 모델 revision은 처음 받을 때 커밋 해시를 적어 두고 이후 모든 명령에 `--revision`으로 고정한다.

## 1. 베이스 Qwen3-8B 기준선 (30~50분)

```bash
vllm serve Qwen/Qwen3-8B --revision <커밋> --host 127.0.0.1 --port 8000 \
  --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 &        # 적재 3~5분
export EXT_LLM_BASE_URL=http://127.0.0.1:8000/v1 EXT_LLM_MODEL=Qwen/Qwen3-8B EXT_LLM_TEMPERATURE=0
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune --label base-qwen3-8b-gpu --limit 20 --out out/plan_accuracy/smoke.json
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune --label base-qwen3-8b-gpu --out out/plan_accuracy/base_gpu_synthetic.json
uv run python -m watt_ai.eval.plan_accuracy run --dataset public    --data out/finetune --label base-qwen3-8b-gpu --out out/plan_accuracy/base_gpu_public.json
```

- 시간: 합성 800문항 × 문항당 0.5~1.5초(프롬프트 약 4천 토큰 prefill + 짧은 출력, 순차 요청) = 400~1,200초 ≈ 7~20분, 공개 20문항 1분 미만.
- smoke에서 `parse_sources.content`가 0인지 먼저 본다(아니면 서버 파서 옵션 확인).

## 2. `train_lora.py --check-only` (5~10분)

```bash
python ai/finetune/train_lora.py --data out/finetune --base Qwen/Qwen3-8B --revision <커밋> --out out/lora --check-only
```

- 확인: 템플릿 일치(50건), `preflight.json`의 `lengths`(가장 긴 샘플·평균·p99 토큰, 정해진 `max_seq_length`).
- `preflight.json`의 `training_estimate`가 **실측 평균 토큰**으로 예상 학습 시간을 낸다(처리량은 `--throughput` 가정값, 기본 2000·4000 토큰/초).
  3단계 시간은 이 값으로 다시 잡는다.

## 3. 학습(1 epoch) → 병합 → 병합 모델 평가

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
python ai/finetune/train_lora.py --data out/finetune --base Qwen/Qwen3-8B --revision <커밋> --out out/lora_e1 --epochs 1
python ai/finetune/merge.py --base Qwen/Qwen3-8B --revision <커밋> --adapter out/lora_e1/adapter --out out/merged_e1
vllm serve out/merged_e1 --host 127.0.0.1 --port 8000 --served-model-name lora-e1-qwen3-8b \
  --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 &
export EXT_LLM_MODEL=lora-e1-qwen3-8b
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune --label lora-e1-gpu --out out/plan_accuracy/lora_e1_gpu_synthetic.json
uv run python -m watt_ai.eval.plan_accuracy run --dataset public    --data out/finetune --label lora-e1-gpu --out out/plan_accuracy/lora_e1_gpu_public.json
uv run python -m watt_ai.eval.plan_accuracy compare out/plan_accuracy/base_gpu_*.json out/plan_accuracy/lora_e1_gpu_*.json --out out/plan_accuracy/compare_gpu.md
```

- 시간(1 epoch): 학습 A100 약 2.3시간 / H100 약 1.15시간 + 병합 10분 + 업로드 10~20분(병합본 약 16GB) + 평가 20~30분.
- 학습 시작 직전 프롬프트 마스킹 확인이 실패하면 멈춘다(TRL 버전 확인).
- **2 epoch를 더 돌릴지**: 1 epoch 결과에서 합성 홀드아웃 strict 인자 완전 일치율이 베이스보다 충분히 오르지 않았고,
  학습 손실이 아직 내려가는 중이면 `--epochs 2 --out out/lora_e2`로 처음부터 다시 학습한다(추가 A100 약 4.6시간 / H100 약 2.3시간).
  홀드아웃은 오르는데 공개 질문 결과가 떨어지면 과적합을 의심하고 늘리지 않는다. 같은 방식으로 병합·평가하고 `lora-e2-gpu` 라벨로 비교표에 더한다.

## 4. RNGD `fxb build` → 서빙 → 같은 평가 (컴파일 시간 미측정 + 1시간 안팎)

`ai/serving/rngd/README.md` 4절 순서대로 한다. 요약:

```bash
# RNGD 서버에서: 병합본 받기 → 해시 대조 → 컴파일(옵션은 fxb build --help로 확인, 아직 미검증)
sha256sum <병합 폴더>/*.safetensors
fxb build <병합 폴더> -o <FXB 폴더> <정밀도·병렬 옵션>
fxb build <베이스 Qwen3-8B 폴더> -o <베이스 FXB 폴더> <같은 옵션>      # 같은 정밀도 기준선
furiosa-llm serve <FXB 폴더> --devices "npu:4" --host 127.0.0.1 --port <포트> \
  --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 \
  --default-chat-template-kwargs '{"enable_thinking": false}'
# 노트북에서: SSH 터널 → .env EXT_LLM_* → make llm-check → smoke(--limit 20) → 전체 평가
uv run python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune --label lora-rngd --out out/plan_accuracy/lora_rngd_synthetic.json
uv run python -m watt_ai.eval.plan_accuracy run --dataset public    --data out/finetune --label lora-rngd --out out/plan_accuracy/lora_rngd_public.json
uv run python -m watt_ai.eval.plan_accuracy compare out/plan_accuracy/*.json --out out/plan_accuracy/compare_all.md
```

- 시간: 컴파일은 처음이라 미측정(기록 대상), 서빙 적재 5~10분, 평가는 SSH 터널 경유 순차 요청이라 20~40분(추정).
- 4-3 일치 확인: `summary.json`의 `render.thinking` = 서빙 `enable_thinking`, 파서 hermes, `prompt_version` 동일.

## 산출물 저장

**기본(제안안): MinIO + HF private.** MinIO 키는 기존 규칙(`raw/<원천>/<run_id>/…`)에 맞춘 제안이며 인프라 확인 후 확정한다.

| 산출물 | 위치 |
|---|---|
| 생성 데이터 `summary.json`, `preflight.json`, `manifest.json`, 어댑터 사본 | MinIO `raw/finetune/$RUN_ID/` |
| run JSON, `compare_*.md`, `llm_check` 출력 | MinIO `reports/plan_accuracy/$RUN_ID/` |
| 어댑터, 병합본(safetensors + `merge_manifest.json`), FXB | HF private `$HF_REPO_ID` (아래 폴더 구성과 같음) |

**대체 경로: Pod에서 MinIO에 닿지 않으면 HF private 저장소 하나에 모두 둔다.** 토큰·저장소 이름은 환경변수로만 넘긴다.

```bash
export HF_TOKEN=<쓰기 토큰> HF_REPO_ID=<조직>/<저장소>        # 셸·.env에만. 명령·문서에 값을 쓰지 않는다
huggingface-cli upload "$HF_REPO_ID" out/lora_e1/adapter  "$RUN_ID/adapter"  --private
huggingface-cli upload "$HF_REPO_ID" out/merged_e1        "$RUN_ID/merged"   --private
huggingface-cli upload "$HF_REPO_ID" out/plan_accuracy    "$RUN_ID/plan_accuracy" --private
huggingface-cli upload "$HF_REPO_ID" out/lora_e1 "$RUN_ID/lora_meta" --include "preflight.json" --include "manifest.json" --private
huggingface-cli upload "$HF_REPO_ID" out/finetune "$RUN_ID/data" --include "summary.json" --private
```

- 저장소 폴더 구성: `<RUN_ID>/{adapter,merged,plan_accuracy,lora_meta,data}/`. 학습 데이터 원본(`train/eval.jsonl`)은 같은 커밋·시드로 다시 만들 수 있으므로 올리지 않는다(해시만 기록).
- `huggingface_hub` 새 CLI면 `huggingface-cli upload` 대신 `hf upload`(인자 같음). 저장소가 없으면 `--private`로 새로 만든다.
- 공개 질문 문장이 들어 있는 public run JSON도 private 저장소에만 둔다.
