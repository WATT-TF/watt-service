"""fp8_spec: 기준 메타데이터 → 양자화 계획, config 병합, 메타데이터 비교, 헤더 읽기. torch 없이 실행된다."""

import importlib.util
import json
import struct
import sys
from pathlib import Path

import pytest

FINETUNE = Path(__file__).resolve().parents[1] / "finetune"
_spec = importlib.util.spec_from_file_location("finetune_fp8_spec", FINETUNE / "fp8_spec.py")
spec = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = spec
_spec.loader.exec_module(spec)
M = spec.TensorMeta

QCONFIG = {"activation_scheme": "dynamic", "fmt": "e4m3", "quant_method": "fp8", "weight_block_size": [128, 128]}
REF_CONFIG = {"architectures": ["Qwen3ForCausalLM"], "hidden_size": 256, "quantization_config": QCONFIG}
REFERENCE = {
    "model.embed_tokens.weight": M("BF16", (1000, 256)),
    "model.layers.0.self_attn.q_proj.weight": M("F8_E4M3", (256, 256)),
    "model.layers.0.self_attn.q_proj.weight_scale_inv": M("F32", (2, 2)),
    "model.layers.0.mlp.down_proj.weight": M("F8_E4M3", (256, 300)),
    "model.layers.0.mlp.down_proj.weight_scale_inv": M("F32", (2, 3)),
    "model.layers.0.input_layernorm.weight": M("BF16", (256,)),
    "lm_head.weight": M("BF16", (1000, 256)),
}
SOURCE = {
    "model.embed_tokens.weight": M("BF16", (1000, 256)),
    "model.layers.0.self_attn.q_proj.weight": M("BF16", (256, 256)),
    "model.layers.0.mlp.down_proj.weight": M("BF16", (256, 300)),
    "model.layers.0.input_layernorm.weight": M("BF16", (256,)),
    "lm_head.weight": M("BF16", (1000, 256)),
}


def test_plan_follows_reference_dtypes_names_and_block():
    plan = spec.build_plan(REF_CONFIG, REFERENCE)
    assert plan.block == (128, 128)
    assert plan.quantized == {
        "model.layers.0.mlp.down_proj.weight": "model.layers.0.mlp.down_proj.weight_scale_inv",
        "model.layers.0.self_attn.q_proj.weight": "model.layers.0.self_attn.q_proj.weight_scale_inv",
    }
    assert set(plan.keep) == {"model.embed_tokens.weight", "model.layers.0.input_layernorm.weight", "lm_head.weight"}
    assert plan.scale_meta["model.layers.0.mlp.down_proj.weight_scale_inv"] == M("F32", (2, 3))
    assert plan.to_json()["scale_suffixes"] == ["_scale_inv"]
    assert spec.source_mismatches(plan, SOURCE) == []


def test_scale_shape_rounds_up():
    assert spec.scale_shape((256, 300), (128, 128)) == (2, 3)
    assert spec.scale_shape((129, 128), (128, 128)) == (2, 1)


def test_plan_rejects_non_block_fp8_or_inconsistent_scales():
    with pytest.raises(ValueError, match="블록 FP8"):
        spec.build_plan({"quantization_config": {"quant_method": "gptq"}}, REFERENCE)
    bad = {**REFERENCE, "model.layers.0.mlp.down_proj.weight_scale_inv": M("F32", (2, 2))}
    with pytest.raises(ValueError, match="블록"):
        spec.build_plan(REF_CONFIG, bad)
    orphan = {k: v for k, v in REFERENCE.items() if k != "model.layers.0.mlp.down_proj.weight_scale_inv"}
    with pytest.raises(ValueError, match="스케일"):
        spec.build_plan(REF_CONFIG, orphan)


def test_source_and_config_mismatches_are_reported():
    plan = spec.build_plan(REF_CONFIG, REFERENCE)
    extra = {**SOURCE, "model.layers.0.extra.weight": M("BF16", (4, 4))}
    del extra["lm_head.weight"]
    problems = spec.source_mismatches(plan, extra)
    assert "기준에만 있음: lm_head.weight" in problems and "병합본에만 있음: model.layers.0.extra.weight" in problems
    assert spec.config_mismatches({"architectures": ["Qwen3ForCausalLM"], "hidden_size": 512}, REF_CONFIG) == [
        "hidden_size: 병합본 512 ≠ 기준 256"
    ]


def test_quantized_config_copies_reference_quantization_config_exactly():
    plan = spec.build_plan(REF_CONFIG, REFERENCE)
    config = spec.quantized_config({"hidden_size": 256, "torch_dtype": "bfloat16"}, plan)
    assert config["quantization_config"] == QCONFIG and config["torch_dtype"] == "bfloat16"


def test_compare_metadata():
    assert spec.compare_metadata(REFERENCE, REFERENCE)["match"] is True
    changed = {**REFERENCE, "model.layers.0.self_attn.q_proj.weight_scale_inv": M("BF16", (2, 2))}
    del changed["lm_head.weight"]
    report = spec.compare_metadata(changed, REFERENCE)
    assert report["match"] is False and report["only_reference"] == ["lm_head.weight"]
    assert report["dtype_mismatch"] == ["model.layers.0.self_attn.q_proj.weight_scale_inv: BF16 ≠ F32"]


def test_read_local_parses_safetensors_headers_without_weights(tmp_path):
    header = {
        "__metadata__": {"format": "pt"},
        "a.weight": {"dtype": "F8_E4M3", "shape": [2, 3], "data_offsets": [0, 6]},
    }
    raw = json.dumps(header).encode()
    (tmp_path / "model.safetensors").write_bytes(struct.pack("<Q", len(raw)) + raw + b"\x00" * 6)
    (tmp_path / "config.json").write_text(json.dumps(REF_CONFIG), encoding="utf-8")
    config, metadata = spec.read_local(tmp_path)
    assert config == REF_CONFIG and metadata == {"a.weight": M("F8_E4M3", (2, 3))}


def _qwen3_8b_fp8_layer(n: int) -> dict:
    """공식 Qwen/Qwen3-8B-FP8 헤더에서 확인한 한 레이어 구성(2026-10-28 조회): 선형 7개 FP8 + BF16 스케일, 정규화 4개 BF16."""
    p = f"model.layers.{n}."
    linear = {
        "self_attn.q_proj": (4096, 4096),
        "self_attn.k_proj": (1024, 4096),
        "self_attn.v_proj": (1024, 4096),
        "self_attn.o_proj": (4096, 4096),
        "mlp.gate_proj": (12288, 4096),
        "mlp.up_proj": (12288, 4096),
        "mlp.down_proj": (4096, 12288),
    }
    meta = {}
    for name, shape in linear.items():
        meta[f"{p}{name}.weight"] = M("F8_E4M3", shape)
        meta[f"{p}{name}.weight_scale_inv"] = M("BF16", (shape[0] // 128, shape[1] // 128))
    for name, size in (
        ("input_layernorm", 4096),
        ("post_attention_layernorm", 4096),
        ("self_attn.q_norm", 128),
        ("self_attn.k_norm", 128),
    ):
        meta[f"{p}{name}.weight"] = M("BF16", (size,))
    return meta


def test_plan_for_official_qwen3_8b_fp8_layout():
    reference = {
        "model.embed_tokens.weight": M("BF16", (151936, 4096)),
        "model.norm.weight": M("BF16", (4096,)),
        "lm_head.weight": M("BF16", (151936, 4096)),
        **_qwen3_8b_fp8_layer(0),
        **_qwen3_8b_fp8_layer(35),
    }
    plan = spec.build_plan({"quantization_config": QCONFIG}, reference)
    assert len(plan.quantized) == 14 and all(s == w + "_scale_inv" for w, s in plan.quantized.items())
    assert {m.dtype for m in plan.scale_meta.values()} == {"BF16"}
    assert plan.scale_meta["model.layers.0.mlp.down_proj.weight_scale_inv"].shape == (32, 96)
    kept = {n.replace("layers.35.", "layers.N.").replace("layers.0.", "layers.N.") for n in plan.keep}
    assert kept == {
        "model.embed_tokens.weight",
        "model.norm.weight",
        "lm_head.weight",
        "model.layers.N.input_layernorm.weight",
        "model.layers.N.post_attention_layernorm.weight",
        "model.layers.N.self_attn.q_norm.weight",
        "model.layers.N.self_attn.k_norm.weight",
    }
