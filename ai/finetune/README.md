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
이 폴더가 RNGD `fxb build`의 입력이다(컴파일·서빙 절차는 `ai/serving/rngd/README.md`에 추가 예정).
