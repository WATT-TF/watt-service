"""ai/finetune/adapter_meta.py: 어댑터 README·adapter_config의 베이스 모델을 HF id로 고정."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

FINETUNE = Path(__file__).resolve().parents[1] / "finetune"
spec = importlib.util.spec_from_file_location("finetune_adapter_meta", FINETUNE / "adapter_meta.py")
meta = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = meta
spec.loader.exec_module(meta)

PEFT_README = "---\nbase_model: /workspace/models/Qwen3-8B\nlibrary_name: peft\ntags:\n- lora\n---\n\n# Model Card\n"


def test_base_id_from_hf_id_or_explicit_value():
    assert meta.resolve_base_id("Qwen/Qwen3-8B", None, base_is_dir=False) == "Qwen/Qwen3-8B"
    assert meta.resolve_base_id("/workspace/models/Qwen3-8B", "Qwen/Qwen3-8B", base_is_dir=True) == "Qwen/Qwen3-8B"


def test_local_folder_without_base_id_stops_before_training():
    with pytest.raises(meta.AdapterMetaError, match="--base-id"):
        meta.resolve_base_id("/workspace/models/Qwen3-8B", None, base_is_dir=True)
    with pytest.raises(meta.AdapterMetaError, match="HF id 형식"):
        meta.resolve_base_id("/workspace/models/Qwen3-8B", "/workspace/models/Qwen3-8B", base_is_dir=True)


def test_readme_base_model_is_replaced_and_rest_kept():
    out = meta.readme_with_base_model(PEFT_README, "Qwen/Qwen3-8B")
    assert out == PEFT_README.replace("/workspace/models/Qwen3-8B", "Qwen/Qwen3-8B")
    added = meta.readme_with_base_model("---\nlibrary_name: peft\n---\nbody\n", "Qwen/Qwen3-8B")
    assert added == "---\nlibrary_name: peft\nbase_model: Qwen/Qwen3-8B\n---\nbody\n"
    assert meta.readme_with_base_model("body\n", "Qwen/Qwen3-8B") == "---\nbase_model: Qwen/Qwen3-8B\n---\nbody\n"


def test_stamp_and_cli_fix_saved_adapter(tmp_path):
    (tmp_path / "adapter_config.json").write_text(
        json.dumps({"base_model_name_or_path": "/workspace/models/Qwen3-8B", "r": 16})
    )
    (tmp_path / "README.md").write_text(PEFT_README)
    assert meta.main([str(tmp_path), "--base-id", "Qwen/Qwen3-8B"]) == 0
    config = json.loads((tmp_path / "adapter_config.json").read_text())
    assert config == {"base_model_name_or_path": "Qwen/Qwen3-8B", "r": 16}
    assert "base_model: Qwen/Qwen3-8B" in (tmp_path / "README.md").read_text()
    assert "/workspace" not in (tmp_path / "README.md").read_text()
    assert meta.main([str(tmp_path), "--base-id", "not-an-id"]) == 2
