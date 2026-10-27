"""infra/checks 검사기 자체 테스트. 임시 소스 트리를 만들어 위반을 잡는지 본다."""

import importlib.util
import sys
from pathlib import Path

import pytest

CHECKS = Path(__file__).resolve().parents[1] / "checks"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, CHECKS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclass 가 모듈을 찾을 수 있게
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def arch(tmp_path, monkeypatch):
    module = _load("check_architecture")
    roots = {name: tmp_path / name / "src" for name in ("watt_contracts", "watt_data", "watt_ai", "watt_be")}
    monkeypatch.setattr(module, "SOURCE_ROOTS", roots)
    monkeypatch.setattr(module, "ENTRYPOINTS", {})
    return module, roots


def _write(root: Path, relative: str, body: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def _messages(module, path: Path) -> list[str]:
    return [v.message for v in module.check_file(path, module.load_config())]


def test_reverse_layer_import_is_rejected(arch):
    module, roots = arch
    path = _write(roots["watt_data"], "watt_data/x.py", "from watt_ai.core import cli\n")
    assert any("[layer]" in m for m in _messages(module, path))


def test_allowed_direction_passes(arch):
    module, roots = arch
    path = _write(roots["watt_ai"], "watt_ai/core/x.py", "from watt_data.query import calculations\n")
    assert _messages(module, path) == []


@pytest.mark.parametrize(
    "body",
    [
        "import chromadb\n",
        "from sentence_transformers import SentenceTransformer\n",
        "import psycopg\n",
        "from watt_ai import ext\n",
        "from ..eval import leakage\n",
        "__import__('faiss')\n",
    ],
)
def test_grading_path_forbidden_imports(arch, body):
    module, roots = arch
    path = _write(roots["watt_ai"], "watt_ai/core/x.py", body)
    assert any("[grading]" in m for m in _messages(module, path))


def test_extension_path_may_use_rag_libraries(arch):
    module, roots = arch
    path = _write(roots["watt_ai"], "watt_ai/ext/rag.py", "import chromadb\nimport psycopg\n")
    assert _messages(module, path) == []


@pytest.mark.parametrize("literal", ["http://localhost:11434", "host.docker.internal:11434", "https://api.x.com/v1"])
def test_grading_path_rejects_hardcoded_endpoints(arch, literal):
    module, roots = arch
    path = _write(roots["watt_ai"], "watt_ai/core/config.py", f"BASE = {literal!r}\n")
    assert any("하드코딩" in m for m in _messages(module, path))


def test_guard_hook_blocks_provided_data(tmp_path, monkeypatch):
    import json
    import subprocess
    import sys

    hook = Path(__file__).resolve().parents[2] / ".claude" / "hooks" / "guard_files.py"
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    cases = {"data/provided/01_x.csv": 2, "data/provided/README.md": 0, ".env": 2, ".env.example": 0, "ai/x.py": 0}
    for relative, expected in cases.items():
        payload = json.dumps({"tool_input": {"file_path": str(tmp_path / relative)}})
        result = subprocess.run([sys.executable, str(hook)], input=payload, text=True, capture_output=True)
        assert result.returncode == expected, relative


def test_phase_checker_detects_problems(tmp_path, monkeypatch):
    module = _load("check_phases")
    phases = tmp_path / "docs" / "phases"
    phases.mkdir(parents=True)
    (phases / "P1.md").write_text(
        "| ID | 담당 | 할 일 | 선행 | 완료 조건 | 기한 | 상태 |\n"
        "|---|---|---|---|---|---|---|\n"
        "| P1-D01 | 담당 | 일 | - | 조건 | 10/28 | 대기 |\n"
        "| P1-D02 | 담당 | 일 | P1-D09 | 조건 | 10/28 | 진행 |\n"
        "| P1-D01 | 담당 | 일 | - | 조건 | 10/28 | 대기 |\n"
        "| P1-A01 | 담당 | 일 | P1-D01 | 조건 | 10/28 | 완료 |\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "PHASES", phases)
    assert module.main() == 1


def test_repository_phase_files_are_valid():
    assert _load("check_phases").main() == 0


def test_module_size_limit(arch, monkeypatch):
    module, roots = arch
    path = _write(roots["watt_ai"], "watt_ai/core/big.py", "x = 1\n" * 301)
    assert any("[size]" in m for m in _messages(module, path))
    small = _write(roots["watt_ai"], "watt_ai/core/small.py", "x = 1\n" * 10)
    assert _messages(module, small) == []


def test_grading_path_cannot_reference_expected_values(arch):
    module, roots = arch
    path = _write(roots["watt_ai"], "watt_ai/core/x.py", "PATH = 'ai/eval_expected/public.json'\n")
    assert any("[grading]" in m for m in _messages(module, path))
