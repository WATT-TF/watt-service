import ast
import importlib
import json
from pathlib import Path

import pytest

from watt_data.paths import find_data_dir, public_questions_path

pytestmark = pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")

ROOT = Path(__file__).resolve().parents[2]


def _run_batch_module():
    # 루트 run_batch.py 는 얇은 진입점이고 본체는 watt_ai.core.cli 다.
    assert "watt_ai.core.cli" in (ROOT / "run_batch.py").read_text(encoding="utf-8")
    return importlib.import_module("watt_ai.core.cli")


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
    first = run_batch.refused_answer("synthetic-first", "first runtime question", 0.0)
    second = run_batch.refused_answer("synthetic-second", "second runtime question", 0.0)

    assert (first["query_id"], first["question"]) == (
        "synthetic-first",
        "first runtime question",
    )
    assert (second["query_id"], second["question"]) == (
        "synthetic-second",
        "second runtime question",
    )
    assert first["query_id"] != second["query_id"]
    assert first["question"] != second["question"]

    # The implementation must not gain a hidden public-answer fixture import.
    tree = ast.parse(Path(run_batch.__file__).read_text(encoding="utf-8"))
    imported_modules = {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert not any("gold" in module.lower() for module in imported_modules)
