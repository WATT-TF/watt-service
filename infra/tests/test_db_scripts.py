"""infra/scripts 의 DB 셸 스크립트가 저장소 루트에서 실행되는지 본다.

두 스크립트는 루트 기준 상대 경로(infra/scripts/db_verify_gate.py, data/db/etl.py)를 쓰므로
루트 계산이 한 단계라도 틀리면 make smoke·db-load 가 경로를 못 찾고 실패한다.
COMPOSE 를 가짜 명령으로 바꿔, 처음 compose 를 부르는 순간의 작업 폴더를 기록하고 바로 멈춘다(DB 접속 없음).
"""

import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "infra" / "scripts"


@pytest.fixture()
def fake_compose(tmp_path):
    record = tmp_path / "cwd.txt"
    fake = tmp_path / "fake-compose"
    fake.write_text(f'#!/usr/bin/env bash\npwd > "{record}"\nexit 1\n', encoding="utf-8")
    fake.chmod(0o755)
    return fake, record


def _run(script: str, args: list[str], fake: Path) -> subprocess.CompletedProcess:
    # 다른 폴더에서 불러도 스크립트가 스스로 루트로 이동해야 한다
    return subprocess.run(
        ["bash", str(SCRIPTS / script), *args],
        cwd=SCRIPTS,
        env={"PATH": "/usr/bin:/bin", "COMPOSE": str(fake)},
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_db_smoke_runs_from_repo_root(fake_compose):
    fake, record = fake_compose
    result = _run("db_smoke.sh", [], fake)
    assert result.returncode != 0  # 가짜 compose 에서 멈춘다
    assert record.read_text(encoding="utf-8").strip() == str(ROOT)


def test_db_load_runs_from_repo_root(fake_compose, tmp_path):
    fake, record = fake_compose
    out = f"out/db-load/pytest-{uuid.uuid4().hex[:8]}"
    try:
        result = _run("db_load.sh", [str(tmp_path), out], fake)
        assert result.returncode != 0
        assert record.read_text(encoding="utf-8").strip() == str(ROOT)
        assert (ROOT / out / "db-load.log").is_file()  # 기록은 루트의 out/db-load 아래에 남는다
    finally:
        for base in (ROOT, ROOT / "infra"):  # 루트를 잘못 잡았을 때 생긴 폴더도 지운다
            shutil.rmtree(base / out, ignore_errors=True)
