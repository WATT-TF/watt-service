"""BF16 병합본(safetensors) → 공식 Qwen/Qwen3-8B-FP8과 같은 블록 FP8 형식. 데이터(보정 세트) 없이 가중치만 양자화한다.

    python ai/finetune/quantize_fp8.py quantize --source out/merged_e1 --reference Qwen/Qwen3-8B-FP8 --out out/merged_e1_fp8
    python ai/finetune/quantize_fp8.py verify --candidate out/base_fp8 --reference <공식 FP8 폴더> [--original <베이스 BF16 폴더>]

양자화(블록 b×b, 기준 config의 weight_block_size):
  블록마다 s = max|W| ÷ 448(FP8 E4M3 최댓값), q = round_fp8(W ÷ s), 저장: weight = q(F8_E4M3), <스케일 이름> = s
  복원: W ≈ q × s (스케일은 곱하는 값, 이름은 기준을 따른다). 값이 모두 0인 블록은 s = 1e-12 ÷ 448.
FP8로 바꿀 텐서와 그대로 둘 텐서, 스케일 이름·dtype·shape는 기준 모델 메타데이터에서 읽는다(fp8_spec.py).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fp8_spec import (  # noqa: E402
    INDEX_FILE,
    QuantPlan,
    build_plan,
    config_mismatches,
    quantized_config,
    read_local,
    read_reference,
    source_mismatches,
)

FP8_MAX = 448.0
_ZERO_AMAX = 1e-12
_SHARD_BYTES = 5 * 1024**3
_SKIP_COPY = {"config.json", INDEX_FILE, "merge_manifest.json", "quantize_manifest.json"}
TORCH_DTYPES = {"BF16": "bfloat16", "F16": "float16", "F32": "float32", "F8_E4M3": "float8_e4m3fn"}


def torch_dtype(name: str):
    import torch

    return getattr(torch, TORCH_DTYPES[name])


def block_quantize(weight, block: tuple[int, int], scale_dtype=None):
    """[out, in] 가중치 → (FP8 텐서 [out, in], 스케일 [ceil(out/b0), ceil(in/b1)]). 계산은 float32."""
    import torch

    w = weight.to(torch.float32)
    rows, cols = w.shape
    b0, b1 = block
    pad_r, pad_c = -rows % b0, -cols % b1
    padded = torch.nn.functional.pad(w, (0, pad_c, 0, pad_r))
    blocks = padded.view(padded.shape[0] // b0, b0, padded.shape[1] // b1, b1)
    scale = blocks.abs().amax(dim=(1, 3)).clamp(min=_ZERO_AMAX) / FP8_MAX
    q = (blocks / scale[:, None, :, None]).clamp(-FP8_MAX, FP8_MAX).to(torch.float8_e4m3fn)
    q = q.view(padded.shape)[:rows, :cols].contiguous()
    return q, scale.to(scale_dtype or torch.float32)


def block_dequantize(q, scale, block: tuple[int, int]):
    """FP8 텐서와 블록 스케일 → float32 가중치(W ≈ q × s)."""
    import torch

    rows, cols = q.shape
    expanded = scale.to(torch.float32).repeat_interleave(block[0], 0).repeat_interleave(block[1], 1)
    return q.to(torch.float32) * expanded[:rows, :cols]


def _source_tensors(model_dir: Path):
    """(이름, 파일) 목록. 텐서는 쓸 때 하나씩 읽는다."""
    index = model_dir / INDEX_FILE
    if index.is_file():
        weight_map = json.loads(index.read_text(encoding="utf-8"))["weight_map"]
        return sorted(weight_map.items())
    from fp8_spec import read_header

    return [(name, "model.safetensors") for name in sorted(read_header(model_dir / "model.safetensors"))]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def quantize_dir(
    source: Path,
    out: Path,
    plan: QuantPlan,
    reference_config: dict,
    shard_bytes: int = _SHARD_BYTES,
    device: str = "cpu",
) -> dict:
    """병합본 폴더 → FP8 폴더(safetensors 샤드·인덱스·config·토크나이저 등). 매니페스트를 돌려준다."""
    from safetensors import safe_open
    from safetensors.torch import save_file

    source_config, source_meta = read_local(source)
    problems = config_mismatches(source_config, reference_config) + source_mismatches(plan, source_meta)
    if problems:
        raise SystemExit("병합본이 기준 모델과 맞지 않는다:\n" + "\n".join(problems[:30]))

    out.mkdir(parents=True, exist_ok=True)
    weight_map: dict[str, str] = {}
    shard: dict = {}
    shard_size, shard_files, total = 0, [], 0

    def flush() -> None:
        nonlocal shard, shard_size
        if shard:
            name = f"model-{len(shard_files) + 1:05d}.safetensors"
            save_file(shard, str(out / name), metadata={"format": "pt"})
            weight_map.update({k: name for k in shard})
            shard_files.append(name)
            shard, shard_size = {}, 0

    for name, file in _source_tensors(source):
        with safe_open(str(source / file), framework="pt") as handle:
            tensor = handle.get_tensor(name)
        if name in plan.quantized:
            scale_name = plan.quantized[name]
            q, s = block_quantize(tensor.to(device), plan.block, torch_dtype(plan.scale_meta[scale_name].dtype))
            produced = {name: q.cpu(), scale_name: s.cpu()}
        else:
            produced = {name: tensor.to(torch_dtype(plan.keep[name].dtype))}
        for key, value in produced.items():
            size = value.numel() * value.element_size()
            if shard and shard_size + size > shard_bytes:
                flush()
            shard[key] = value.contiguous()
            shard_size += size
            total += size
    flush()

    index = {"metadata": {"total_size": total}, "weight_map": dict(sorted(weight_map.items()))}
    (out / INDEX_FILE).write_text(json.dumps(index, indent=2), encoding="utf-8")
    (out / "config.json").write_text(json.dumps(quantized_config(source_config, plan), indent=2), encoding="utf-8")
    for path in source.iterdir():  # 토크나이저·채팅 템플릿·generation_config 등
        if path.is_file() and path.suffix != ".safetensors" and path.name not in _SKIP_COPY:
            shutil.copy2(path, out / path.name)
    manifest = {
        "source": str(source),
        "plan": plan.to_json(),
        "shards": {name: _sha256(out / name) for name in shard_files},
    }
    (out / "quantize_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    q = sub.add_parser("quantize", help="BF16 병합본 → FP8")
    q.add_argument("--source", type=Path, required=True, help="BF16 HF 폴더(merge.py 출력 또는 베이스)")
    q.add_argument("--reference", default="Qwen/Qwen3-8B-FP8", help="목표 형식 기준(HF id 또는 로컬 폴더)")
    q.add_argument("--reference-revision", default=None)
    q.add_argument("--out", type=Path, required=True)
    q.add_argument("--device", default="cpu", help="양자화 계산 장치(cpu·cuda). 결과는 같은 규칙, cuda가 빠르다")
    v = sub.add_parser("verify", help="양자화 결과를 공식 FP8과 비교")
    v.add_argument("--candidate", type=Path, required=True)
    v.add_argument("--reference", type=Path, required=True, help="공식 FP8 로컬 폴더(가중치 포함)")
    v.add_argument("--original", type=Path, default=None, help="양자화 전 BF16 폴더(복원 오차 비교용, 선택)")
    v.add_argument("--report", type=Path, default=None)
    args = parser.parse_args(argv)

    if args.command == "quantize":
        reference_config, reference_meta = read_reference(args.reference, args.reference_revision)
        plan = build_plan(reference_config, reference_meta)
        manifest = quantize_dir(args.source, args.out, plan, reference_config, device=args.device)
        manifest["reference"] = {"id": args.reference, "revision": args.reference_revision}
        (args.out / "quantize_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            json.dumps({k: v for k, v in manifest["plan"].items() if k != "keep_names"}, ensure_ascii=False, indent=2)
        )
        return 0

    from fp8_verify import verify

    report = verify(args.candidate, args.reference, args.original)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        args.report.write_text(text, encoding="utf-8")
    print(text)
    return 0 if report["metadata"]["match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
