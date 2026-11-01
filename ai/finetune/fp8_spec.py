"""FP8 목표 형식(공식 Qwen/Qwen3-8B-FP8)을 메타데이터에서 읽어 양자화 계획을 만든다. torch 없이 동작한다.

목표 형식을 코드에 적지 않고 기준 모델에서 읽는다:
- `config.json`의 `quantization_config`(그대로 복사), `weight_block_size`
- safetensors 헤더의 텐서별 dtype·shape: dtype이 F8_E4M3인 텐서가 양자화 대상이고,
  그 이름으로 시작하는 다른 텐서 하나가 스케일이다(이름·dtype·shape 모두 기준을 따른다). 나머지는 그대로 둔다.
"""

from __future__ import annotations

import json
import math
import struct
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FP8_DTYPE = "F8_E4M3"
INDEX_FILE = "model.safetensors.index.json"
# 병합본과 기준이 같은 모델 구조인지 확인할 config 키
ARCH_KEYS = (
    "architectures",
    "hidden_size",
    "intermediate_size",
    "num_hidden_layers",
    "num_attention_heads",
    "num_key_value_heads",
    "head_dim",
    "vocab_size",
    "tie_word_embeddings",
)


@dataclass(frozen=True)
class TensorMeta:
    dtype: str  # safetensors 표기: BF16·F32·F8_E4M3 …
    shape: tuple[int, ...]


Metadata = dict[str, TensorMeta]


@dataclass(frozen=True)
class QuantPlan:
    block: tuple[int, int]
    quantized: dict[str, str]  # 가중치 이름 → 스케일 이름
    scale_meta: dict[str, TensorMeta]  # 스케일 이름 → 기준 dtype·shape
    keep: dict[str, TensorMeta]  # 그대로 두는 텐서 → 기준 dtype·shape
    quantization_config: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {
            "block": list(self.block),
            "quantization_config": self.quantization_config,
            "quantized_count": len(self.quantized),
            "keep_count": len(self.keep),
            "scale_dtypes": sorted({m.dtype for m in self.scale_meta.values()}),
            "keep_dtypes": sorted({m.dtype for m in self.keep.values()}),
            "scale_suffixes": sorted({s[len(w) :] for w, s in self.quantized.items()}),
            "keep_names": sorted(self.keep),
        }


# ── 메타데이터 읽기 ───────────────────────────────────────────────────
def read_header(path: Path) -> Metadata:
    """safetensors 파일 헤더(앞 8바이트 길이 + JSON)만 읽는다. 가중치는 읽지 않는다."""
    with path.open("rb") as handle:
        (length,) = struct.unpack("<Q", handle.read(8))
        header = json.loads(handle.read(length))
    header.pop("__metadata__", None)
    return {name: TensorMeta(info["dtype"], tuple(info["shape"])) for name, info in header.items()}


def read_local(model_dir: Path) -> tuple[dict[str, Any], Metadata]:
    """로컬 HF 폴더 → (config, 텐서 메타데이터)."""
    config = json.loads((model_dir / "config.json").read_text(encoding="utf-8"))
    index = model_dir / INDEX_FILE
    files = (
        sorted(set(json.loads(index.read_text())["weight_map"].values())) if index.is_file() else ["model.safetensors"]
    )
    metadata: Metadata = {}
    for name in files:
        metadata.update(read_header(model_dir / name))
    return config, metadata


def read_hub(repo_id: str, revision: str | None) -> tuple[dict[str, Any], Metadata]:
    """HF 저장소 → (config, 메타데이터). 헤더만 범위 요청으로 받는다(가중치 다운로드 없음)."""
    from huggingface_hub import get_safetensors_metadata, hf_hub_download

    config = json.loads(Path(hf_hub_download(repo_id, "config.json", revision=revision)).read_text(encoding="utf-8"))
    repo = get_safetensors_metadata(repo_id, revision=revision)
    metadata: Metadata = {}
    for file_meta in repo.files_metadata.values():
        metadata.update({n: TensorMeta(t.dtype, tuple(t.shape)) for n, t in file_meta.tensors.items()})
    return config, metadata


def read_reference(reference: str, revision: str | None = None) -> tuple[dict[str, Any], Metadata]:
    path = Path(reference)
    return read_local(path) if path.is_dir() else read_hub(reference, revision)


# ── 계획 ──────────────────────────────────────────────────────────────
def scale_shape(shape: tuple[int, ...], block: tuple[int, int]) -> tuple[int, int]:
    """[out, in] 가중치의 블록 스케일 shape(나누어떨어지지 않으면 올림)."""
    out_features, in_features = shape
    return math.ceil(out_features / block[0]), math.ceil(in_features / block[1])


def build_plan(reference_config: Mapping[str, Any], reference: Metadata) -> QuantPlan:
    qconfig = dict(reference_config.get("quantization_config") or {})
    if qconfig.get("quant_method") != "fp8" or "weight_block_size" not in qconfig:
        raise ValueError(f"기준 모델이 블록 FP8 형식이 아니다: {qconfig}")
    block = tuple(int(b) for b in qconfig["weight_block_size"])
    quantized: dict[str, str] = {}
    scale_meta: dict[str, TensorMeta] = {}
    for name, meta in sorted(reference.items()):
        if meta.dtype != FP8_DTYPE:
            continue
        companions = [n for n in reference if n != name and n.startswith(name) and reference[n].dtype != FP8_DTYPE]
        if len(companions) != 1:
            raise ValueError(f"{name}: 스케일 텐서를 하나로 정할 수 없다({companions})")
        scale = companions[0]
        if len(meta.shape) != 2 or reference[scale].shape != scale_shape(meta.shape, block):
            raise ValueError(f"{scale}: shape {reference[scale].shape}가 블록 {block} 규칙과 다르다")
        quantized[name] = scale
        scale_meta[scale] = reference[scale]
    if not quantized:
        raise ValueError("기준 모델에 FP8 텐서가 없다")
    keep = {n: m for n, m in reference.items() if n not in quantized and n not in scale_meta}
    return QuantPlan(block, quantized, scale_meta, keep, qconfig)


def source_mismatches(plan: QuantPlan, source: Metadata) -> list[str]:
    """병합본(BF16) 텐서가 기준의 '양자화 대상 + 그대로 두는 텐서'와 이름·shape가 같은지. 문제 목록."""
    expected = {**{n: None for n in plan.quantized}, **plan.keep}
    problems = [f"기준에만 있음: {n}" for n in sorted(set(expected) - set(source))]
    problems += [f"병합본에만 있음: {n}" for n in sorted(set(source) - set(expected))]
    for name in sorted(set(expected) & set(source)):
        meta = plan.keep.get(name)
        if meta is not None and meta.shape != source[name].shape:
            problems.append(f"{name}: shape {source[name].shape} ≠ 기준 {meta.shape}")
    return problems


def config_mismatches(source_config: Mapping[str, Any], reference_config: Mapping[str, Any]) -> list[str]:
    return [
        f"{key}: 병합본 {source_config.get(key)!r} ≠ 기준 {reference_config.get(key)!r}"
        for key in ARCH_KEYS
        if key in reference_config and source_config.get(key) != reference_config.get(key)
    ]


def quantized_config(source_config: Mapping[str, Any], plan: QuantPlan) -> dict[str, Any]:
    """병합본 config에 기준의 quantization_config를 그대로 붙인다."""
    return {**source_config, "quantization_config": dict(plan.quantization_config)}


# ── 비교(검증) ────────────────────────────────────────────────────────
def compare_metadata(candidate: Metadata, reference: Metadata) -> dict[str, Any]:
    names_c, names_r = set(candidate), set(reference)
    common = sorted(names_c & names_r)
    dtype_diff = [n for n in common if candidate[n].dtype != reference[n].dtype]
    shape_diff = [n for n in common if candidate[n].shape != reference[n].shape]
    return {
        "tensor_count": {"candidate": len(names_c), "reference": len(names_r)},
        "only_candidate": sorted(names_c - names_r),
        "only_reference": sorted(names_r - names_c),
        "dtype_mismatch": [f"{n}: {candidate[n].dtype} ≠ {reference[n].dtype}" for n in dtype_diff],
        "shape_mismatch": [f"{n}: {candidate[n].shape} ≠ {reference[n].shape}" for n in shape_diff],
        "match": names_c == names_r and not dtype_diff and not shape_diff,
    }
