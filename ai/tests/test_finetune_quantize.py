"""quantize_fp8·fp8_verify 수치 테스트: 작은 가짜 텐서로 블록 양자화·복원 오차, 제외 텐서 유지, 폴더 양자화 → 검증.

torch·safetensors가 있어야 실행된다(학습용 가상환경, 또는 `uv run --with torch --with safetensors`). 없으면 건너뛴다.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
safetensors_torch = pytest.importorskip("safetensors.torch")

FINETUNE = Path(__file__).resolve().parents[1] / "finetune"


def _load(name: str):
    sys.path.insert(0, str(FINETUNE))
    spec = importlib.util.spec_from_file_location(name, FINETUNE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


fp8_spec = _load("fp8_spec")
quantize = _load("quantize_fp8")
fp8_verify = _load("fp8_verify")
BLOCK = (128, 128)


def test_block_roundtrip_error_is_within_fp8_precision():
    torch.manual_seed(0)
    w = (torch.randn(300, 200) * 0.02).to(torch.bfloat16)  # 블록에 나누어떨어지지 않는 shape
    q, s = quantize.block_quantize(w, BLOCK)
    assert q.dtype == torch.float8_e4m3fn and q.shape == w.shape
    assert s.dtype == torch.float32 and s.shape == (3, 2)
    restored = quantize.block_dequantize(q, s, BLOCK)
    w32 = w.float()
    step = s.repeat_interleave(128, 0).repeat_interleave(128, 1)[:300, :200]
    # E4M3 유효숫자 3비트: 정규수 상대오차 ≤ 2^-4, 아주 작은 값은 서브노멀 간격(s × 2^-9) 이내
    assert torch.all((restored - w32).abs() <= w32.abs() * 2**-4 + step * 2**-9 + 1e-12)
    assert ((restored - w32).norm() / w32.norm()).item() < 0.05


def test_block_max_maps_to_fp8_max_and_scale_dtype_follows_request():
    w = torch.zeros(128, 128)
    w[3, 5] = -2.0
    q, s = quantize.block_quantize(w, BLOCK, torch.bfloat16)
    assert s.dtype == torch.bfloat16 and q.float()[3, 5].item() == -448.0
    assert quantize.block_dequantize(q, s, BLOCK)[3, 5].item() == pytest.approx(-2.0, rel=1e-2)


def test_zero_block_stays_zero_with_finite_scale():
    q, s = quantize.block_quantize(torch.zeros(128, 256), BLOCK)
    assert torch.count_nonzero(q.float()) == 0 and torch.isfinite(s).all() and (s > 0).all()


QCONFIG = {"activation_scheme": "dynamic", "fmt": "e4m3", "quant_method": "fp8", "weight_block_size": [128, 128]}


def _fake_models(tmp_path, scale_dtype="F32"):
    torch.manual_seed(1)
    tensors = {
        "model.embed_tokens.weight": torch.randn(16, 8).to(torch.bfloat16),
        "model.layers.0.self_attn.q_proj.weight": (torch.randn(256, 130) * 0.05).to(torch.bfloat16),
        "model.layers.0.mlp.down_proj.weight": (torch.randn(130, 256) * 0.05).to(torch.bfloat16),
        "model.layers.0.input_layernorm.weight": torch.ones(8).to(torch.bfloat16),
        "lm_head.weight": torch.randn(16, 8).to(torch.bfloat16),
    }
    source = tmp_path / "merged"
    source.mkdir()
    safetensors_torch.save_file(tensors, str(source / "model.safetensors"), metadata={"format": "pt"})
    (source / "config.json").write_text(json.dumps({"architectures": ["Qwen3ForCausalLM"], "torch_dtype": "bfloat16"}))
    (source / "tokenizer.json").write_text("{}")
    (source / "generation_config.json").write_text("{}")
    (source / "merge_manifest.json").write_text("{}")
    M = fp8_spec.TensorMeta
    reference = {}
    for name, t in tensors.items():
        if name.endswith("proj.weight"):
            reference[name] = M("F8_E4M3", tuple(t.shape))
            reference[name + "_scale_inv"] = M(scale_dtype, fp8_spec.scale_shape(tuple(t.shape), BLOCK))
        else:
            reference[name] = M("BF16", tuple(t.shape))
    ref_config = {"architectures": ["Qwen3ForCausalLM"], "quantization_config": QCONFIG}
    return source, tensors, fp8_spec.build_plan(ref_config, reference), ref_config, reference


@pytest.mark.parametrize("scale_dtype", ["F32", "BF16"])
def test_quantize_dir_matches_plan_and_keeps_excluded_tensors(tmp_path, scale_dtype):
    source, tensors, plan, ref_config, reference = _fake_models(tmp_path, scale_dtype)
    out = tmp_path / "fp8"
    quantize.quantize_dir(source, out, plan, ref_config, shard_bytes=4096)  # 샤드 여러 개

    config, meta = fp8_spec.read_local(out)
    assert config["quantization_config"] == QCONFIG
    assert fp8_spec.compare_metadata(meta, reference)["match"] is True  # 이름·dtype·shape가 기준과 같다
    index = json.loads((out / "model.safetensors.index.json").read_text())
    assert len(set(index["weight_map"].values())) > 1
    loader = fp8_verify._Loader(out)
    for name in plan.keep:  # 제외 텐서는 바이트까지 그대로
        assert torch.equal(loader.get(name).view(torch.uint8), tensors[name].view(torch.uint8))
    assert (out / "tokenizer.json").is_file() and (out / "generation_config.json").is_file()
    assert not (out / "merge_manifest.json").exists() and (out / "quantize_manifest.json").is_file()


def test_verify_reports_identity_and_dequant_error(tmp_path):
    source, _, plan, ref_config, _ = _fake_models(tmp_path)
    out = tmp_path / "fp8"
    quantize.quantize_dir(source, out, plan, ref_config)
    report = fp8_verify.verify(out, out, original=source)
    assert report["metadata"]["match"] is True and report["fp8_tensors_compared"] == 2
    assert report["fp8_byte_match"]["min"] == 1.0 and report["scale_rel_error"]["max"] == 0.0
    assert report["kept_exact"]["rate"] == 1.0
    assert report["dequant_rel_error"]["candidate"]["max"] < 0.05


def test_quantize_dir_refuses_source_that_does_not_match_reference(tmp_path):
    source, _, plan, ref_config, _ = _fake_models(tmp_path)
    bad_config = {**ref_config, "hidden_size": 999}
    with pytest.raises(SystemExit, match="맞지 않는다"):
        quantize.quantize_dir(source, tmp_path / "x", plan, bad_config)
