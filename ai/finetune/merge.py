"""LoRA 어댑터를 bf16 베이스에 병합해 safetensors로 저장한다(`fxb build` 입력).

    python ai/finetune/merge.py --base Qwen/Qwen3-8B --adapter out/lora/adapter --out out/merged

베이스는 학습과 같은 모델·revision을 bf16으로 다시 읽는다(4bit 베이스 병합 금지). 저장 후 점검:
모든 가중치가 bf16, LoRA 키가 남지 않음, 토크나이저(채팅 템플릿 포함) 동봉. 결과는 커밋하지 않는다(MinIO·HF private).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Iterable, Mapping
from pathlib import Path


def check_merged_state(dtypes: Mapping[str, str], expected_dtype: str = "torch.bfloat16") -> list[str]:
    """병합 결과 점검(순수 함수): 문제 목록(비면 정상)."""
    problems = [f"LoRA 키가 남음: {name}" for name in dtypes if "lora_" in name]
    problems += [f"{name}: {dtype}" for name, dtype in dtypes.items() if dtype != expected_dtype]
    return problems


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _shards(directory: Path) -> Iterable[Path]:
    return sorted(directory.glob("*.safetensors"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base", required=True)
    parser.add_argument("--revision", default=None)
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("out/merged"))
    args = parser.parse_args(argv)

    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    base = AutoModelForCausalLM.from_pretrained(
        args.base, revision=args.revision, torch_dtype=torch.bfloat16, device_map="cpu"
    )
    merged = PeftModel.from_pretrained(base, str(args.adapter)).merge_and_unload()
    problems = check_merged_state({name: str(p.dtype) for name, p in merged.state_dict().items()})
    if problems:
        raise SystemExit("병합 점검 실패:\n" + "\n".join(problems[:20]))

    args.out.mkdir(parents=True, exist_ok=True)
    merged.save_pretrained(str(args.out), safe_serialization=True, max_shard_size="5GB")
    AutoTokenizer.from_pretrained(str(args.adapter)).save_pretrained(str(args.out))
    shards = list(_shards(args.out))
    if not shards:
        raise SystemExit("safetensors 파일이 만들어지지 않았다")
    manifest = {
        "base": args.base,
        "revision": args.revision,
        "adapter": str(args.adapter),
        "dtype": "bfloat16",
        "shards": {p.name: _sha256(p) for p in shards},
    }
    (args.out / "merge_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
