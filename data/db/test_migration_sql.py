"""스키마 이름 전환 SQL과 적재 코드의 일치 확인(DB 없이 실행).

- inspect.sql의 기대 열·조회 인덱스 열·표 목록이 mapping.json과 etl.py가 만드는 표와 같은지
- 진입 파일 4개가 ON_ERROR_STOP을 먼저 켜고 방향(src·dst)·모드를 맞게 정하는지
- DB 코드·SQL에 옛 스키마 이름(evidence.<근거 표>)이 남지 않았는지(전환 도구·구조 대조 도구는 제외)
"""

import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import etl  # noqa: E402

MIG = HERE / "migrations" / "20261026_schema_evidence_to_metadata"
SPECS = json.loads((HERE / "mapping.json").read_text(encoding="utf-8"))
META = [s for s in SPECS if s["table"].startswith("metadata.")]
INSPECT = (MIG / "inspect.sql").read_text(encoding="utf-8")
OLD_REF = re.compile(r'(^|[^A-Za-z0-9_])"?evidence"?\.\"?(facility_crosswalk|gen_evidence_daily|capacity_history)')


def expected_columns():
    out = []
    for s in META:
        t = s["table"].split(".")[1]
        cols = [("load_id", "text", True), ("row_key", "text", True)]
        cols += [(c, etl._col_type(k), False) for c, k in s["columns"].items()]
        cols += [("source_file", "text", True), ("raw_record", etl.raw_type(s), True), ("row_hash", "text", True)]
        out += [(t, i, c, k, nn) for i, (c, k, nn) in enumerate(cols, 1)]
    return out


class InspectMatchesMapping(unittest.TestCase):
    def test_tables(self):
        self.assertEqual(
            sorted(s["table"] for s in META),
            ["metadata.capacity_history", "metadata.facility_crosswalk", "metadata.gen_evidence_daily"],
        )
        tb = re.findall(r"\('(\w+)', '([^']+)', ARRAY\[([^\]]*)\]\)", INSPECT)
        self.assertEqual(sorted((t, f) for t, f, _ in tb), sorted((s["table"].split(".")[1], s["file"]) for s in META))

    def test_columns(self):
        got = [
            (t, int(i), c, k, nn == "true")
            for t, i, c, k, nn in re.findall(r"^ \('(\w+)',(\d+),'([^']*)','(\w+)',(true|false)\)", INSPECT, re.M)
        ]
        self.assertEqual(sorted(got), sorted(expected_columns()))

    def test_lookup_index_columns(self):
        tb = {
            t: [x.strip().strip("'") for x in cols.split(",")]
            for t, _, cols in re.findall(r"\('(\w+)', '([^']+)', ARRAY\[([^\]]*)\]\)", INSPECT)
        }
        for s in META:
            cols = [x for x in ["알림ID", "설비ID", "facility_id", "일자", "date", "시작"] if x in s["columns"]]
            self.assertEqual(tb[s["table"].split(".")[1]], ["load_id", *cols], s["table"])
            name = s["table"].replace(".", "_") + "_lookup"
            self.assertIn(f'CREATE INDEX IF NOT EXISTS "{name}"', etl.schema([(s, [])]))

    def test_area_is_input_folder_not_schema(self):
        # area는 etl.py가 입력 폴더(--provided/--evidence)를 고르는 값이다. monitoring.alerts도 evidence 입력이다.
        self.assertEqual({s["area"] for s in SPECS}, {"provided", "evidence"})
        self.assertEqual(
            {s["table"].split(".")[0] for s in SPECS if s["area"] == "evidence"}, {"metadata", "monitoring"}
        )


class EntryFiles(unittest.TestCase):
    CASES = {
        "precheck.sql": ("evidence", "metadata", "check"),
        "apply.sql": ("evidence", "metadata", "apply"),
        "rollback_precheck.sql": ("metadata", "evidence", "check"),
        "rollback.sql": ("metadata", "evidence", "apply"),
    }

    def test_direction_and_stop_on_error(self):
        for name, (src, dst, mode) in self.CASES.items():
            text = (MIG / name).read_text(encoding="utf-8")
            lines = [x for x in text.splitlines() if x.startswith("\\")]
            self.assertEqual(
                lines,
                [
                    "\\set ON_ERROR_STOP on",
                    f"\\set src {src}",
                    f"\\set dst {dst}",
                    f"\\set mode {mode}",
                    "\\ir run.sql",
                ],
                name,
            )


class NoOldSchemaReference(unittest.TestCase):
    def test_db_code(self):
        skip = {HERE / "check_existing_schema.sql"}
        files = [
            *HERE.glob("*.py"),
            *HERE.glob("*.sql"),
            *(HERE / "scripts").glob("*.sh"),
            *(HERE / "scripts").glob("*.py"),
        ]
        bad = []
        for f in files:
            if f in skip or f.name == "pg16_schema_rename_check.sh":
                continue
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if OLD_REF.search(line):
                    bad.append(f"{f.name}:{n}")
        self.assertEqual(bad, [])
        self.assertIn("CREATE SCHEMA IF NOT EXISTS metadata;", etl.schema([]))
        self.assertNotIn("evidence;", etl.schema([]))


if __name__ == "__main__":
    unittest.main()
