"""replay/schema.py: 커밋한 replay_schema.sql = 생성 결과, 권한·외래 키·잠금 키 규칙."""

from __future__ import annotations

import re
from pathlib import Path

from watt_data.replay import schema
from watt_data.replay.tables import TABLES

ROOT = Path(__file__).resolve().parents[2]
SQL_FILE = ROOT / "data" / "db" / "admin" / "replay_schema.sql"


def test_committed_sql_is_generated():
    assert SQL_FILE.read_text(encoding="utf-8") == schema.render(), (
        "uv run python -m watt_data.replay.schema > data/db/admin/replay_schema.sql"
    )


def test_no_functions_and_readers_get_views_only():
    sql = schema.render()
    # 함수 없음(request_step 안 만듦)
    assert "CREATE FUNCTION" not in sql.upper() and "SECURITY DEFINER" not in sql.upper()
    grants = re.findall(r"^GRANT .*$", sql, flags=re.M)
    assert grants[0] == "GRANT USAGE ON SCHEMA replay TO watt_app, watt_readonly;"
    (select,) = [g for g in grants if g.startswith("GRANT SELECT")]
    objects = re.match(r"GRANT SELECT ON (.*) TO watt_app, watt_readonly;$", select).group(1).split(", ")
    views = re.findall(r"^CREATE OR REPLACE VIEW (replay\.\w+) AS$", sql, flags=re.M)
    assert objects == views and all(name.startswith("replay.v_") for name in views)
    assert len(grants) == 2


def test_day_rows_reference_published_days():
    sql = schema.render()
    for name in [t.name for t in TABLES] + ["alert_days"]:
        block = re.search(rf"CREATE TABLE IF NOT EXISTS replay\.{name} \((.*?)\n\);", sql, flags=re.S).group(1)
        assert 'FOREIGN KEY (generation, "일자") REFERENCES replay.published_days' in block, name
    for view in [f"v_{t.name}" for t in TABLES] + ["v_alert_days", "v_alerts"]:
        body = re.search(rf"VIEW replay\.{view} AS\n(.*?);\n", sql, flags=re.S).group(1)
        assert "c.public_until" in body and "JOIN replay.clock c ON t.generation = c.generation" in body, view


def test_lock_key_matches_infra():
    assert schema.LOCK_KEY == 87001402
    assert "87001402" in (ROOT / "infra" / "db" / "replay_init.sql").read_text(encoding="utf-8")
    assert f"pg_advisory_xact_lock({schema.LOCK_KEY})" in schema.render()
