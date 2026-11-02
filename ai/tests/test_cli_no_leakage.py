import ast
import importlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from watt_ai.core import service
from watt_ai.core.config import LLMSettings
from watt_data.paths import find_data_dir, public_questions_path

pytestmark = pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")

ROOT = Path(__file__).resolve().parents[2]


def _run_batch_module():
    # 루트 run_batch.py 는 얇은 진입점이고 본체는 watt_ai.core.cli 다.
    assert "watt_ai.core.cli" in (ROOT / "run_batch.py").read_text(encoding="utf-8")
    return importlib.import_module("watt_ai.core.cli")


OFF = LLMSettings("", "", "", 0.0, 1.0, {})


def _synthetic_frames(tmp_path):
    path = Path(__file__).with_name("assembly_fakes.py")
    spec = importlib.util.spec_from_file_location("assembly_fakes", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("assembly_fakes", module)
    spec.loader.exec_module(module)
    return module.synthetic_frames(tmp_path, [f"2025-01-{d:02d}" for d in range(1, 32)])


def _production_source() -> str:
    roots = [ROOT / "ai" / "src" / "watt_ai" / "core", ROOT / "data" / "src" / "watt_data" / "query"]
    paths = sorted(ROOT.glob("run_*.py")) + sorted(path for root in roots for path in root.rglob("*.py"))
    return "\n".join(path.read_text(encoding="utf-8") for path in paths)


def _public_rows() -> list[dict[str, str]]:
    return [json.loads(line) for line in public_questions_path().read_text(encoding="utf-8").splitlines()]


def test_generation_code_does_not_embed_public_questions_or_gold_files():
    source = _production_source()

    # Public records are test input, not source literals.  Loading them here keeps
    # this check independent of the current question IDs and wording.
    for row in _public_rows():
        assert row["query_id"] not in source
        assert row["question"] not in source

    forbidden_reference_names = (
        "05_questions_public.jsonl",
        "06_answer_example_answered.json",
        "06_answer_example_partial.json",
        "06_answer_example_refused.json",
    )
    assert not any(name in source for name in forbidden_reference_names)

    # Keep this a source-level guard against adding hard-coded answer fixtures or
    # prompt examples to the generation path.
    for path in sorted(
        (ROOT / "contracts" / "src" / "watt_contracts" / "schemas" / "examples").glob("06_answer_example_*.json")
    ):
        example = json.loads(path.read_text(encoding="utf-8"))
        for value in example.values():
            if isinstance(value, str) and len(value) >= 24:
                assert value not in source


def test_answer_generation_uses_only_the_request_record_and_schema(tmp_path, monkeypatch):
    run_batch = _run_batch_module()
    frames = _synthetic_frames(tmp_path)
    first = service.answer(
        "synthetic-first",
        "가나태양광 2025년 1월 REC 발급 내역",
        frames_loader=lambda: frames,
        settings_loader=lambda: OFF,
    )
    second = service.answer(
        "synthetic-second",
        "가나태양광 2025년 1월 REC 판매 내역",
        frames_loader=lambda: frames,
        settings_loader=lambda: OFF,
    )

    assert (first["query_id"], first["question"]) == (
        "synthetic-first",
        "가나태양광 2025년 1월 REC 발급 내역",
    )
    assert (second["query_id"], second["question"]) == (
        "synthetic-second",
        "가나태양광 2025년 1월 REC 판매 내역",
    )
    assert first["query_id"] != second["query_id"]
    assert first["question"] != second["question"]

    # The implementation must not gain a hidden public-answer fixture import.
    tree = ast.parse(Path(run_batch.__file__).read_text(encoding="utf-8"))
    imported_modules = {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert not any("gold" in module.lower() for module in imported_modules)
