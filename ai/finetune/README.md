# 도구 계획 LoRA 파인튜닝 (확장 경로)

채점 경로(`run_batch.py`·`LLM_*`)와 무관하다. 학습 데이터·어댑터·병합 모델·FXB는 커밋하지 않는다(`out/`, MinIO·HF private).

## 0. 합성 데이터 (로컬)

```bash
uv run python -m watt_ai.ext.finetune --out out/finetune      # summary.json의 leakage.passed가 true여야 학습 스크립트가 진행한다
```

- system 프롬프트는 `watt_ai.core.prompts.plan_prompt`(서빙과 같은 함수). 버전은 `summary.json`의 `render.prompt_version`.
  계획 프롬프트 버전이 바뀌면 다시 생성만 하면 된다.
- thinking은 기본 꺼짐(서빙 `enable_thinking: false`와 같음). 서빙을 켜고 쓸 때만 `--thinking`으로 생성한다.

## 1. 학습 (GPU Pod, bf16 LoRA)

```bash
pip install -r ai/finetune/requirements.txt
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
컴파일·서빙 절차는 `ai/serving/rngd/README.md` 4절, 전체 실행 순서는 `RUNBOOK.md`.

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

파인튜닝 후의 비교 경로(BF16·FP8, GPU·RNGD, 관문)와 최종 비교표 열은 `RUNBOOK.md` 3~5단계를 따른다.
RNGD: `ai/serving/rngd/README.md`대로 띄우고 `EXT_LLM_BASE_URL`·`EXT_LLM_MODEL`만 바꾼다(코드 변경 없음).
Ollama: `EXT_LLM_BASE_URL=http://<호스트>:11434/v1`. thinking 끄는 옵션은 서버마다 달라 `EXT_LLM_EXTRA_BODY`로 넘긴다.

비교표:

```bash
uv run python -m watt_ai.eval.plan_accuracy compare out/plan_accuracy/*.json --out out/plan_accuracy/compare.md
```

- 요청 본문에 `chat_template_kwargs.enable_thinking`을 생성 데이터의 thinking 값으로 넣는다(모르는 서버는 무시).
- 한 run JSON에 모델·엔드포인트(키·쿼리 제거)·temperature·프롬프트 버전·데이터 시드·정규화 규칙(`norm_v1`)·지표·문항별 결과가 남는다.
  같은 커밋·같은 데이터(`summary.json`)로 모델만 바꿔 비교한다. 결과 파일은 커밋하지 않는다(PR 본문·DEC에 표만 붙인다).
- `--limit N`으로 먼저 몇 문항만 돌려 접속·파서를 확인한다(`parse_sources.content`가 0이 아니면 서버 tool-call 파서 설정 문제).
