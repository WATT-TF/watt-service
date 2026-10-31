"""watt_data.db.repository 를 DB 없이 확인한다: 백엔드 import 경로, data/db 진입점, 적재 확인(require_load·get_active_load).

조회 결과가 파일 기반과 같은지는 data/db/test_db_contract.py(DB 필요)가 본다.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from watt_data.db import repository

ROOT = Path(__file__).resolve().parents[2]
EBID = "20261021T063836Z-3672598b"


class FakeConn:
    """repository 가 쓰는 cursor().execute / fetchone 만 흉내 낸다. SQL 안의 표 이름으로 돌려줄 행을 고른다."""

    def __init__(self, rows):
        self.rows = rows  # 표 이름 → fetchone 결과

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params):
        self.result = next(row for table, row in self.rows.items() if f"FROM {table} " in f"{sql} ")

    def fetchone(self):
        return self.result


def load_row(status="VALIDATED", quality="REVIEWED", info_build_id=EBID):
    return (status, quality, EBID, {"build_id": info_build_id}, [])


def test_public_names_exist():
    assert all(hasattr(repository, name) for name in repository.__all__)


def test_db_folder_entry_point_is_the_same_module_code():
    spec = importlib.util.spec_from_file_location("repository_entry", ROOT / "data" / "db" / "repository.py")
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    for name in repository.__all__:
        assert getattr(entry, name) is getattr(repository, name)


def test_import_does_not_need_psycopg():
    probe = "import sys, watt_data.db.repository; print('psycopg' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_require_load_returns_build_info():
    conn = FakeConn({"pipeline.loads": load_row()})
    assert repository.require_load(conn, "L1") == (EBID, {"build_id": EBID}, [])


@pytest.mark.parametrize(
    "row, require_reviewed",
    [
        (None, False),  # 적재 없음
        (load_row(status="FAILED"), False),  # 검증 안 됨
        (load_row(quality="UNREVIEWED"), True),  # 검토 전 적재는 서비스 조회 거부
        (load_row(info_build_id="other"), False),  # build_info 와 evidence_build_id 다름
    ],
)
def test_require_load_refuses(row, require_reviewed):
    with pytest.raises(repository.LoadNotAvailableError):
        repository.require_load(FakeConn({"pipeline.loads": row}), "L1", require_reviewed)


def test_require_load_unreviewed_allowed_only_when_asked():
    conn = FakeConn({"pipeline.loads": load_row(quality="UNREVIEWED")})
    assert repository.require_load(conn, "L1", require_reviewed=False)[0] == EBID


def test_active_load():
    conn = FakeConn({"pipeline.active_load": ("L1",), "pipeline.loads": load_row()})
    assert repository.get_active_load(conn) == "L1"


@pytest.mark.parametrize("active, row", [(None, load_row()), (("L1",), load_row(quality="UNREVIEWED"))])
def test_active_load_refuses(active, row):
    with pytest.raises(repository.LoadNotAvailableError):
        repository.get_active_load(FakeConn({"pipeline.active_load": active, "pipeline.loads": row}))
