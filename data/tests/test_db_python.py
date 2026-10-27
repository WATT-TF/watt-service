"""Interpreter prechecks must finish before logs or Docker side effects."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _python_without_psycopg(tmp_path):
    venv = tmp_path / "nomod-venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    # These shell-script tests run on POSIX (including WSL).
    py = venv / "bin" / "python"
    probe = subprocess.run(
        [
            str(py),
            "-c",
            """
try:
    import psycopg
except ModuleNotFoundError as exc:
    if exc.name != 'psycopg':
        raise
    print('psycopg absent')
else:
    raise AssertionError('psycopg is available in the empty venv')
""",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert probe.stdout.strip() == "psycopg absent"
    return str(py)


@pytest.mark.parametrize("script", ["pg16_check.sh"])
@pytest.mark.parametrize("kind", ["empty", "blank", "missing", "directory", "no_module"])
def test_invalid_python_has_no_side_effects(tmp_path, script, kind):
    marker = tmp_path / "docker-called"
    docker = tmp_path / "docker"
    docker.write_text(f'#!/bin/sh\ntouch "{marker}"\nexit 99\n')
    docker.chmod(0o755)
    log = tmp_path / "new" / "check.log"
    values = {"empty": "", "blank": " \t ", "missing": str(tmp_path / "missing"), "directory": str(tmp_path)}
    py = _python_without_psycopg(tmp_path) if kind == "no_module" else values[kind]
    env = dict(os.environ, DB_PY=py, PATH=str(tmp_path) + ":" + os.environ["PATH"])
    p = subprocess.run(
        ["bash", str(ROOT / "data/db/scripts" / script), str(tmp_path), str(ROOT / "data/evidence/results"), str(log)],
        env=env,
        capture_output=True,
        text=True,
    )
    assert p.returncode == 2, p.stderr
    assert "중단:" in p.stderr
    assert not log.parent.exists() and not marker.exists()
