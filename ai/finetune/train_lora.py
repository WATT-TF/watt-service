"""도구 계획 bf16 LoRA 학습(GPU Pod). QLoRA(4bit 베이스)는 쓰지 않는다 — 병합 결과가 bf16이어야 `fxb build`에 넣을 수 있다.

    uv pip install -r ai/finetune/requirements.txt  # 인덱스 옵션은 requirements.txt 머리 주석
    python ai/finetune/train_lora.py --data out/finetune --base Qwen/Qwen3-8B --out out/lora [--check-only]

단계(순서대로, 어긋나면 멈춘다):
  0. 학습 라이브러리 import(torch·transformers.PreTrainedModel·peft·trl·datasets, 있으면 torchvision). --check-only도 한다
  1. 데이터 읽기: 생성기 출력(train/eval.jsonl, tools.json, summary.json). thinking·프롬프트 버전은 summary에서 읽는다
  2. 템플릿 일치: 렌더링한 prompt+completion == tokenizer.apply_chat_template(messages, tools, **render.template_kwargs)
     (모델 프로필 값은 summary.json `render`에 있다. 다른 모델은 rerender 출력을 --data로 준다)
  3. 토큰 길이 실측: 이 Pod의 토크나이저로 전 샘플을 세어 max_seq_length를 정하고(잘리는 샘플 0),
     학습 샘플 평균 토큰으로 예상 학습 시간을 낸다(처리량은 --throughput 가정값). --check-only면 여기서 끝
  4. 학습기 구성 → 프롬프트 마스킹 확인: 손실이 completion(assistant 응답) 토큰에만 걸리는지 실제 배치로 확인
  5. 학습 → 어댑터·매니페스트 저장(out/ 아래, 커밋 금지). 어댑터 메타데이터의 베이스는 HF id(--base-id)로 적는다. 병합은 merge.py
"""

from __future__ import annotations

import argparse
import functools
import inspect
import json
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adapter_meta import AdapterMetaError, resolve_base_id, stamp_base_model  # noqa: E402
from checks import (  # noqa: E402
    CheckError,
    check_label_mask,
    check_template,
    check_training_imports,
    estimate_training_hours,
    measure_lengths,
    trainer_prompt,
)

LORA_TARGETS = ("q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj")
_MASK_CHECK_ROWS = 8


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def load_generated(data_dir: Path) -> tuple[list[dict], list[dict], list[dict], dict]:
    summary = json.loads((data_dir / "summary.json").read_text(encoding="utf-8"))
    if summary.get("leakage", {}).get("passed") is not True:
        raise CheckError(f"생성 데이터 누출 검사가 통과 상태가 아니다: {summary.get('leakage')}")
    tools = json.loads((data_dir / "tools.json").read_text(encoding="utf-8"))
    return _read_jsonl(data_dir / "train.jsonl"), _read_jsonl(data_dir / "eval.jsonl"), tools, summary


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--data", type=Path, default=Path("out/finetune"))
    p.add_argument("--base", required=True, help="베이스 모델(HF id 또는 경로). RNGD 지원 아키텍처(예: Qwen3-8B)")
    p.add_argument("--revision", default=None, help="베이스 모델 revision(재현용, 매니페스트에 기록)")
    p.add_argument(
        "--base-id",
        default=None,
        help="어댑터 README·adapter_config에 적을 HF id. --base가 로컬 폴더면 필수(예: Qwen/Qwen3-8B)",
    )
    p.add_argument("--out", type=Path, default=Path("out/lora"))
    p.add_argument("--max-seq-length", type=int, default=None, help="생략하면 실측 최대 + 여유를 64 배수로 올림")
    p.add_argument("--epochs", type=float, default=1.0, help="기본 1. 1 epoch 평가 후 필요하면 늘려 다시 돌린다")
    p.add_argument("--lr", type=float, default=1e-4)
    p.add_argument("--batch-size", type=int, default=4)
    p.add_argument("--grad-accum", type=int, default=4)
    p.add_argument("--lora-r", type=int, default=16)
    p.add_argument("--lora-alpha", type=int, default=32)
    p.add_argument("--lora-dropout", type=float, default=0.05)
    p.add_argument(
        "--lora-target-regex",
        default=None,
        help="LoRA 대상 층 정규식. 생략하면 LORA_TARGETS. 비전·오디오 탑이 있는 모델은 텍스트 층만 지정한다",
    )
    p.add_argument("--attn", default="sdpa", help="attn_implementation. 이름 또는 하위 설정별 JSON")
    p.add_argument(
        "--eos-token",
        default=None,
        help="학습 중 completion 끝 토큰. 토크나이저 eos와 다른 모델만 준다(저장하는 토크나이저는 원래 값)",
    )
    p.add_argument("--seed", type=int, default=20261028)
    p.add_argument(
        "--throughput",
        default="2000,4000",
        help="예상 학습 시간 계산용 처리량 가정(토큰/초, 쉼표 구분). 예: A100 2000, H100 4000",
    )
    p.add_argument("--check-only", action="store_true", help="0·2·3단계(import·템플릿·길이)만 하고 끝낸다")
    return p


def _attn_kwarg(value: str) -> str | dict[str, str]:
    """`sdpa`처럼 이름 하나, 또는 하위 설정별 JSON(오디오 탑이 sdpa를 지원하지 않는 모델)."""
    return json.loads(value) if value.startswith("{") else value


def _warmup_kwargs(config_class, ratio: float) -> dict:
    """transformers 5는 warmup_ratio를 없애고 warmup_steps에 비율(1 미만)을 받는다."""
    key = "warmup_ratio" if "warmup_ratio" in inspect.signature(config_class).parameters else "warmup_steps"
    return {key: ratio}


def _git_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _token_counter(tokenizer):
    @functools.cache
    def count(text: str) -> int:
        return len(tokenizer(text, add_special_tokens=False)["input_ids"])

    return count


def verify_masking(trainer, tokenizer, records: list[dict]) -> None:
    """학습기가 만든 실제 배치에서 라벨 마스크를 확인한다(TRL 버전이 바뀌어도 동작으로 확인)."""
    rows = [trainer.train_dataset[i] for i in range(min(_MASK_CHECK_ROWS, len(trainer.train_dataset)))]
    batch = trainer.data_collator(rows)
    count = _token_counter(tokenizer)
    check_label_mask(
        batch["labels"].tolist(),
        batch["input_ids"].tolist(),
        [count(r["completion"]) for r in records[: len(rows)]],
        # 학습기가 만드는 토큰 수: 프롬프트는 특수 토큰(BOS)을 붙여 센다
        [len(tokenizer(trainer_prompt(tokenizer, r["prompt"]))["input_ids"]) for r in records[: len(rows)]],
    )


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    base_id = resolve_base_id(args.base, args.base_id, base_is_dir=Path(args.base).is_dir())  # 학습 전에 멈춘다
    imports = check_training_imports()  # 데이터·토크나이저보다 먼저: 환경 문제를 check-only에서 잡는다
    train_records, eval_records, tools, summary = load_generated(args.data)
    thinking = bool(summary["render"]["thinking"])
    args.out.mkdir(parents=True, exist_ok=True)

    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(args.base, revision=args.revision)
    render = summary["render"]  # 이전 summary(프로필 키 없음)는 Qwen3 본 경로 값
    checked = check_template(
        train_records + eval_records,
        tokenizer.apply_chat_template,
        tools,
        template_kwargs=render.get("template_kwargs", {"enable_thinking": thinking}),
        suffix=render.get("template_suffix", "\n"),
        full=render.get("template_renders_tool_calls", True),
    )
    count = _token_counter(tokenizer)
    lengths = measure_lengths(
        train_records + eval_records,
        count,
        requested=args.max_seq_length,
        model_limit=getattr(tokenizer, "model_max_length", None),
    )
    train_lengths = measure_lengths(train_records, count)  # 같은 문자열은 캐시에서 센다
    estimate = estimate_training_hours(
        len(train_records),
        args.epochs,
        train_lengths.total_mean,
        [float(t) for t in args.throughput.split(",") if t.strip()],
    )
    report = {
        "imports": imports,
        "template_checked": checked,
        "lengths": asdict(lengths),
        "training_estimate": estimate,
        "thinking": thinking,
        "base_id": base_id,
        "profile": summary["render"].get("profile", "qwen3-8b"),
    }
    (args.out / "preflight.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.check_only:
        return 0

    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM
    from trl import SFTConfig, SFTTrainer

    model = AutoModelForCausalLM.from_pretrained(
        args.base, revision=args.revision, torch_dtype=torch.bfloat16, attn_implementation=_attn_kwarg(args.attn)
    )
    model.config.use_cache = False
    lora = LoraConfig(
        r=args.lora_r,
        lora_alpha=args.lora_alpha,
        lora_dropout=args.lora_dropout,
        target_modules=args.lora_target_regex or list(LORA_TARGETS),
        task_type="CAUSAL_LM",
    )
    config = SFTConfig(
        output_dir=str(args.out / "checkpoints"),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        gradient_accumulation_steps=args.grad_accum,
        learning_rate=args.lr,
        lr_scheduler_type="cosine",
        **_warmup_kwargs(SFTConfig, 0.03),
        bf16=True,
        gradient_checkpointing=True,
        max_length=lengths.max_seq_length,
        completion_only_loss=True,  # 프롬프트 마스킹: 손실은 completion(assistant 응답)에만
        packing=False,
        eval_strategy="epoch",
        save_strategy="epoch",
        logging_steps=10,
        report_to="none",
        **({"eos_token": args.eos_token} if args.eos_token else {}),
        seed=args.seed,
    )
    pick = lambda rs: Dataset.from_list(
        [{"prompt": trainer_prompt(tokenizer, r["prompt"]), "completion": r["completion"]} for r in rs]
    )
    original_eos = tokenizer.eos_token
    trainer = SFTTrainer(
        model=model,
        args=config,
        train_dataset=pick(train_records),
        eval_dataset=pick(eval_records),
        processing_class=tokenizer,
        peft_config=lora,
    )
    verify_masking(trainer, tokenizer, train_records)
    result = trainer.train()

    tokenizer.eos_token = original_eos
    adapter_dir = args.out / "adapter"
    trainer.save_model(str(adapter_dir))
    tokenizer.save_pretrained(str(adapter_dir))
    stamp_base_model(adapter_dir, base_id)  # 로컬 경로가 README 메타데이터에 남으면 HF 업로드가 거부된다
    manifest = {
        "base": args.base,
        "base_id": base_id,
        "revision": args.revision,
        "git_commit": _git_commit(),
        "precision": "bf16 LoRA (no quantization)",
        "lora": {"r": args.lora_r, "alpha": args.lora_alpha, "dropout": args.lora_dropout, "targets": LORA_TARGETS},
        "train": {"epochs": args.epochs, "lr": args.lr, "batch": args.batch_size, "grad_accum": args.grad_accum},
        "max_seq_length": lengths.max_seq_length,
        "data": {k: summary[k] for k in ("config", "render", "tools")},
        "train_loss": result.training_loss,
        "eval": trainer.evaluate(),
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (CheckError, AdapterMetaError) as error:
        print(f"점검 실패: {error}", file=sys.stderr)
        raise SystemExit(2) from None
