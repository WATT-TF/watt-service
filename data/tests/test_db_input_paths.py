"""Process-level checks for DB test input configuration, without a DB server."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from watt_data.paths import find_data_dir

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "data" / "evidence" / "results"
VARIABLES = ("WATT_POC_INPUT", "EVIDENCE_RESULTS")


def run_check(values, case="test_dataset.ActualInput.test_deterministic_load_id", default=None, cwd=None):
    env = dict(os.environ)
    for name in (*VARIABLES, "DATABASE_URL", "LOAD_ID"):
        env.pop(name, None)
    env.update(values)
    script = "import sys,unittest; sys.path.insert(0,sys.argv[1]); "
    if default is not None:
        script += "import input_paths; input_paths.PROVIDED_DEFAULT=sys.argv[3]; "
    script += (
        "r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromName(sys.argv[2])); "
        "sys.exit(not r.wasSuccessful())"
    )
    return subprocess.run(
        [sys.executable, "-c", script, str(ROOT / "data" / "db"), case, str(default)],
        cwd=cwd or ROOT,
        env=env,
        text=True,
        capture_output=True,
    )


@pytest.mark.parametrize("variable", VARIABLES)
@pytest.mark.parametrize("kind", ["absent", "file", "incomplete", "empty", "whitespace"])
def test_explicit_invalid_directory_fails_without_db(tmp_path, variable, kind):
    path = tmp_path / "configured input"
    if kind == "file":
        path.write_text("not a directory")
    elif kind == "incomplete":
        path.mkdir()
    value = {"empty": "", "whitespace": " \t "}.get(kind, str(path))
    p = run_check({variable: value})
    assert p.returncode != 0, p.stderr
    assert variable in p.stderr
    if kind == "incomplete":
        assert "missing required files" in p.stderr
    elif kind not in ("empty", "whitespace"):
        assert str(path) in p.stderr and "not a directory" in p.stderr
    else:
        assert "empty or whitespace-only" in p.stderr


def test_unset_missing_default_still_skips(tmp_path):
    p = run_check({}, default=tmp_path / "missing-default")
    assert p.returncode == 0, p.stderr
    assert "skipped" in p.stderr and "unset variable; default input unavailable" in p.stderr


@pytest.mark.parametrize("kind", ["absent", "empty", "whitespace", "file", "incomplete"])
@pytest.mark.parametrize("variable", VARIABLES)
def test_contract_module_validates_explicit_paths_even_without_connection(tmp_path, variable, kind):
    target = tmp_path / "input"
    if kind == "file":
        target.touch()
    elif kind == "incomplete":
        target.mkdir()
    value = {"empty": "", "whitespace": " \t "}.get(kind, str(target))
    p = run_check({variable: value}, case="test_db_contract")
    assert p.returncode != 0, p.stderr
    assert variable in p.stderr and "ValueError" in p.stderr


@pytest.fixture
def real_inputs():
    info = json.loads((RESULTS / "build_info.json").read_text())
    provided = find_data_dir() or Path(info["inputs"]["00_설비마스터.csv"]["path"]).parent
    if not provided.is_dir():
        pytest.skip("original input package unavailable for actual ETL subprocess")
    return provided


@pytest.mark.parametrize("dirname", ["EVIDENCE", "valid input with spaces"])
def test_valid_custom_relative_path_runs_dataset(tmp_path, real_inputs, dirname):
    # Names are unrestricted; symlinks preserve the actual evidence bytes.
    (tmp_path / dirname).symlink_to(RESULTS, target_is_directory=True)
    (tmp_path / "provided input").symlink_to(real_inputs, target_is_directory=True)
    p = run_check({"WATT_POC_INPUT": "provided input", "EVIDENCE_RESULTS": dirname}, cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "test_deterministic_load_id" in p.stderr and " ... ok" in p.stderr
    assert "skipped" not in p.stderr


def test_explicit_bad_input_is_not_hidden_by_missing_default(tmp_path):
    p = run_check({"EVIDENCE_RESULTS": str(tmp_path / "bad")}, default=tmp_path / "missing-default")
    assert p.returncode != 0 and "EVIDENCE_RESULTS" in p.stderr


@pytest.mark.parametrize(
    "variable,files,missing",
    [
        (
            "WATT_POC_INPUT",
            (
                "00_설비마스터.csv",
                "01_보령태양광_발전량_일별.csv",
                "02_보령ASOS_일별집계.csv",
                "03_SMP_육지_일별집계_시간별포함.csv",
                "04_통합_설비일별_발전x기상xSMP.csv",
            ),
            "00_설비마스터.csv",
        ),
        (
            "EVIDENCE_RESULTS",
            (
                "build_info.json",
                "alerts.json",
                "gen_evidence_daily.jsonl",
                "facility_crosswalk.csv",
                "capacity_history.csv",
            ),
            "build_info.json",
        ),
    ],
)
def test_missing_required_file_with_other_files_present(tmp_path, variable, files, missing):
    for name in files:
        if name != missing:
            (tmp_path / name).touch()
    p = run_check({variable: str(tmp_path)})
    assert p.returncode != 0, p.stderr
    assert "missing required files" in p.stderr and missing in p.stderr
