"""3-B 사전 생성 모드와 관리자 SQL의 정적 계약. DB에 연결하지 않는다.

실제 PostgreSQL 16 역할 검증은 tests/integration/verify_3b_load.py가 한다.
"""

import re
import unittest
from pathlib import Path

import etl

HERE = Path(__file__).resolve().parent
ADMIN = HERE / "admin"


def schemas_in(text):
    return tuple(re.findall(r"'(\w+)'", re.search(r"ARRAY\[([^\]]+)\]", text).group(1)))


class SchemaModeTests(unittest.TestCase):
    def test_create_mode_keeps_local_initialisation(self):
        sql = etl.schema([])
        for s in etl.DATA_SCHEMAS:
            self.assertIn(f"CREATE SCHEMA IF NOT EXISTS {s};", sql)

    def test_precreated_mode_emits_no_schema_creation(self):
        self.assertNotIn("CREATE SCHEMA", etl.schema([], "precreated"))
        self.assertIn("CREATE TABLE IF NOT EXISTS pipeline.loads", etl.schema([], "precreated"))

    def test_unknown_mode_rejected(self):
        with self.assertRaises(ValueError):
            etl.schema([], "auto")

    def test_precreated_check_fails_without_creating_or_reowning(self):
        check = etl.precreated_check()
        self.assertEqual(schemas_in(check), etl.DATA_SCHEMAS)
        for needle in ("데이터 스키마가 없습니다", "스키마 소유자가 적재 계정", "소유가 아닌 객체", "TEMP"):
            self.assertIn(needle, check)
        for forbidden in ("CREATE SCHEMA", "ALTER SCHEMA", "OWNER TO", "GRANT", "REVOKE"):
            self.assertNotIn(forbidden, check)


class AdminSqlTests(unittest.TestCase):
    def test_schema_lists_match_etl(self):
        prepare = (ADMIN / "prepare_data_schemas.sql").read_text(encoding="utf-8")
        self.assertEqual(schemas_in(prepare), etl.DATA_SCHEMAS)
        grant = (ADMIN / "grant_data_read.sql").read_text(encoding="utf-8")
        for line in [l for l in grant.splitlines() if "SCHEMA" in l and not l.startswith("--")]:
            listed = re.search(r"SCHEMA ([a-z_, ]+?)(?:\s+(?:TO|GRANT)\b|$)", line.strip()).group(1)
            self.assertEqual(tuple(x.strip() for x in listed.split(",")), etl.DATA_SCHEMAS, line)

    def test_prepare_never_grants_database_create_or_changes_owner(self):
        prepare = (ADMIN / "prepare_data_schemas.sql").read_text(encoding="utf-8")
        code = "\n".join(l for l in prepare.splitlines() if not l.lstrip().startswith("--"))
        self.assertIn("GRANT CONNECT, TEMP ON DATABASE", code)
        self.assertNotRegex(code, r"GRANT[^;]*\bCREATE\b[^;]*ON DATABASE")
        self.assertNotIn("OWNER TO", code)
        self.assertIn("AUTHORIZATION %I", code)

    def test_default_privileges_target_the_creating_role(self):
        grant = (ADMIN / "grant_data_read.sql").read_text(encoding="utf-8")
        self.assertIn('ALTER DEFAULT PRIVILEGES FOR ROLE :"loader_role"', grant)
        code = "\n".join(l for l in grant.splitlines() if not l.lstrip().startswith("--"))
        self.assertNotRegex(code, r"GRANT\s+(ALL|INSERT|UPDATE|DELETE|TRUNCATE|CREATE)")

    def test_entry_files_stop_on_error(self):
        for name in ("prepare_data_schemas.sql", "grant_data_read.sql"):
            lines = [l for l in (ADMIN / name).read_text(encoding="utf-8").splitlines() if l and not l.startswith("--")]
            self.assertEqual(lines[0], "\\set ON_ERROR_STOP on", name)


if __name__ == "__main__":
    unittest.main()
