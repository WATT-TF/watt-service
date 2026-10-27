"""실제 입력에 대한 ETL 검증과 적재 중단 조건 테스트. DB에 연결하지 않는다.

환경변수: WATT_POC_INPUT(제공 00~04 폴더), EVIDENCE_RESULTS(기본 ../evidence/results)
두 입력 변수 모두 명시한 값이 잘못되면 DB 연결 여부와 무관하게 실패한다.
미설정만 기본값을 쓰며 상대 경로는 실행 cwd 기준이다.
실행: python3 -m unittest discover -s DB -p 'test_*.py' -v
"""

import json
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from etl import load_inputs  # noqa: E402
from input_paths import EVIDENCE_FILES, PROVIDED_DEFAULT, PROVIDED_FILES, input_directory

PROVIDED, provided_unavailable = input_directory("WATT_POC_INPUT", PROVIDED_DEFAULT, PROVIDED_FILES)
EVIDENCE, evidence_unavailable = input_directory(
    "EVIDENCE_RESULTS", HERE.parent / "evidence" / "results", EVIDENCE_FILES
)
UNAVAILABLE = "; ".join(reason for reason in (provided_unavailable, evidence_unavailable) if reason)
HAVE = not UNAVAILABLE


@unittest.skipUnless(HAVE, UNAVAILABLE)
class ActualInput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds, cls.info, cls.report = load_inputs(PROVIDED, EVIDENCE)
        cls.by = {s["table"]: rows for s, rows in cls.ds}

    def test_deterministic_load_id(self):
        self.assertEqual(self.report["load_id"], load_inputs(PROVIDED, EVIDENCE)[2]["load_id"])
        self.assertEqual(self.report["evidence_build_id"], self.info["build_id"])

    def test_rows_and_known_values(self):
        gen = self.by["provided.generation_daily"]
        self.assertEqual(sum(v["발전량_kWh"] == 0 for _, v, _ in gen), 31)
        ev = self.by["metadata.gen_evidence_daily"]
        self.assertEqual(sum(v["provided_status"] == "행 없음" for _, v, _ in ev), 10)
        aug = sum(
            (v["발전량_kWh"] for _, v, _ in gen if v["설비ID"] == "BR-PV03" and v["일자"].startswith("2025-08")),
            Decimal(0),
        )
        self.assertEqual(aug, Decimal("118226.496"))
        alerts = self.by["monitoring.alerts"]
        self.assertEqual(len(self.by["monitoring.alert_dates"]), sum(v["일수"] for _, v, _ in alerts))
        self.assertEqual([v["순번"] for _, v, _ in alerts], list(range(1, len(alerts) + 1)))

    def test_raw_records_keep_structure(self):
        a = {v["알림ID"]: raw for _, v, raw in self.by["monitoring.alerts"]}["MISSING_ROW-SB-PV01-2024-12-12"]
        self.assertEqual(a["해당일자"], [f"2024-12-{x}" for x in range(12, 18)])
        self.assertTrue(a["한계"] and a["근거_출처키"] and a["build_id"])
        e = {(v["facility_id"], v["date"]): raw for _, v, raw in self.by["metadata.gen_evidence_daily"]}
        rec = e[("SB-PV01", "2024-12-13")]
        self.assertIsNone(rec["provided"]["generation_kwh"])
        self.assertEqual(rec["solar_api"]["generation_kwh"], 0)
        self.assertEqual(len(rec["filedata_api"]), 4)


@unittest.skipUnless(HAVE, UNAVAILABLE)
class StopsOnMismatch(unittest.TestCase):
    """불일치가 있으면 SQL을 만들기 전에 ValueError로 중단."""

    def copy(self):
        t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t)
        (t / "p").mkdir()
        (t / "e").mkdir()
        for f in PROVIDED_FILES:
            shutil.copy2(PROVIDED / f, t / "p" / f)
        for f in EVIDENCE_FILES:
            shutil.copy2(EVIDENCE / f, t / "e" / f)
        return t / "p", t / "e"

    def expect(self, p, e, text):
        with self.assertRaises(ValueError) as cm:
            load_inputs(p, e)
        self.assertIn(text, str(cm.exception))

    def edit_jsonl(self, path, fn):
        lines = path.read_text(encoding="utf-8").splitlines()
        path.write_text("\n".join(fn(lines)) + "\n", encoding="utf-8")

    def test_provided_hash_differs_from_evidence_inputs(self):
        p, e = self.copy()
        f = p / "01_보령태양광_발전량_일별.csv"
        f.write_bytes(f.read_bytes() + b"\r\n")  # 내용은 그대로 읽히지만 파일 해시가 달라짐
        self.expect(p, e, "해시가 근거 생성")

    def test_duplicate_key(self):
        p, e = self.copy()
        f = p / "01_보령태양광_발전량_일별.csv"
        lines = f.read_text(encoding="utf-8-sig").splitlines()
        f.write_text("\n".join(lines + [lines[1]]) + "\n", encoding="utf-8-sig")
        self.expect(p, e, "중복 키")

    def test_jsonl_build_id(self):
        p, e = self.copy()

        def fn(lines):
            r = json.loads(lines[3])
            r["build_id"] = "other"
            lines[3] = json.dumps(r, ensure_ascii=False)
            return lines

        self.edit_jsonl(e / "gen_evidence_daily.jsonl", fn)
        self.expect(p, e, "build_id")

    def test_alerts_build_id(self):
        p, e = self.copy()
        a = json.loads((e / "alerts.json").read_text(encoding="utf-8"))
        a[0]["build_id"] = "other"
        (e / "alerts.json").write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")
        self.expect(p, e, "build_id")

    def test_affected_dates_inconsistent(self):
        p, e = self.copy()
        a = json.loads((e / "alerts.json").read_text(encoding="utf-8"))
        x = next(i for i in a if i["알림ID"] == "MISSING_ROW-SB-PV01-2024-12-12")
        x["해당일자"] = x["해당일자"][:-1]
        (e / "alerts.json").write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")
        self.expect(p, e, "해당일자")

    def test_evidence_value_differs_from_01(self):
        p, e = self.copy()

        def fn(lines):
            for i, line in enumerate(lines):
                r = json.loads(line)
                if r["provided"]["status"] == "값 있음":
                    r["provided"]["generation_kwh"] = 999999
                    lines[i] = json.dumps(r, ensure_ascii=False)
                    break
            return lines

        self.edit_jsonl(e / "gen_evidence_daily.jsonl", fn)
        self.expect(p, e, "수치 불일치")

    def test_evidence_row_removed(self):
        p, e = self.copy()
        self.edit_jsonl(e / "gen_evidence_daily.jsonl", lambda lines: lines[1:])
        self.expect(p, e, "건수 불일치")

    def test_missing_input_hash_record(self):
        p, e = self.copy()
        info = json.loads((e / "build_info.json").read_text(encoding="utf-8"))
        del info["inputs"]
        (e / "build_info.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        self.expect(p, e, "inputs")


if __name__ == "__main__":
    unittest.main()
