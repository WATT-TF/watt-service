"""알림 목록·상세 조회 검증. data/evidence/results(실제 생성 결과)를 읽기만 하고, 변조 시나리오는 임시 복사본에서 한다.

실행: python3 -m unittest discover -s tests -v   (data/evidence/results가 없으면 건너뜀)
"""

import json
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
from watt_data.evidence.alert_query import (
    DEFAULT_RESULTS,
    AlertNotFoundError,
    BuildMismatchError,  # noqa: E402
    EvidenceIntegrityError,
    get_alert_detail,
    get_alert_list,
)
from watt_data.evidence.sources import FILEDATA_GEN_SCOPE  # noqa: E402

HAVE = (DEFAULT_RESULTS / "gen_evidence_daily.jsonl").exists()
CASE = "MISSING_ROW-SB-PV01-2024-12-12"


def expected_filedata_status(version, day):
    """적용 범위 설정으로부터 행이 없는 날의 기대 판정을 정한다(정답을 미리 고정하지 않음)."""
    sc = FILEDATA_GEN_SCOPE[version]
    if sc["end"] and day > sc["end"] or sc["start"] and day < sc["start"]:
        return "대상 기간 밖"
    if sc["confirmed"] and sc["start"] and sc["end"]:
        return "미반환"
    return "범위 미확정"


def numbers_ok(obj):
    """JSON 숫자는 int/float/None만 (Decimal 등이 섞이지 않음)."""
    if isinstance(obj, dict):
        return all(numbers_ok(v) for v in obj.values())
    if isinstance(obj, list):
        return all(numbers_ok(v) for v in obj)
    return obj is None or isinstance(obj, (str, bool, int, float))


@unittest.skipUnless(HAVE, "data/evidence/results 없음 — data/src/watt_data/evidence/build.py 먼저 실행")
class Detail(unittest.TestCase):
    def test_missing_case(self):
        d = get_alert_detail(CASE)
        days = [f"2024-12-{x}" for x in range(12, 18)]
        self.assertEqual(d["affected_dates"], days)
        self.assertEqual([x["date"] for x in d["daily_evidence"]], days)
        self.assertEqual(d["summary"]["cause_status"], "원인 미확인")
        for x in d["daily_evidence"]:
            self.assertEqual(x["provided"]["status"], "행 없음")
            self.assertIsNone(x["provided"]["generation_kwh"])  # 누락은 null
            self.assertEqual(x["solar_api"]["status"], "값 있음")
            self.assertEqual(x["solar_api"]["generation_kwh"], 0)  # API의 0은 0으로 유지
            self.assertEqual(x["solar_api"]["nonzero_hours"], 0)
            for f in x["filedata_api"]:
                self.assertEqual(f["status"], expected_filedata_status(f["version"], x["date"]), f["version"])
        self.assertIn("API의 0 기록만으로 실제 발전이 없었다고 확정할 수 없음", d["limitations"])
        self.assertTrue(all(s.get("run_id") for s in d["sources"]))
        self.assertEqual({s["source"] for s in d["sources"]}, {"filedata_gen", "solargen"})
        json.dumps(d, ensure_ascii=False)
        self.assertTrue(numbers_ok(d))
        self.assertEqual(d["detail"], {})  # 추가 값은 효율 저하일만

    def test_low_efficiency_detail(self):
        d = get_alert_detail("LOW_EFFICIENCY-BR-PV05-2025-08-23")
        self.assertEqual((d["type"], d["type_label"], d["level"]), ("LOW_EFFICIENCY", "효율 저하일", "확인 요청"))
        self.assertEqual(d["affected_dates"], ["2025-08-23", "2025-08-24"])
        x = d["detail"]
        self.assertEqual((x["representative_ratio"], x["representative_date"]), (0.5218, "2025-08-24"))
        self.assertEqual([y["date"] for y in x["daily"]], d["affected_dates"])
        self.assertEqual(x["comparison_text"], d["comparison_text"])
        self.assertEqual(d["summary"]["cause_status"], "원인 미확인")
        self.assertEqual(d["sources"], [])  # API 수집본을 쓰지 않음(제공 01·02만)
        self.assertTrue(numbers_ok(d))

    def test_every_alert(self):
        alerts = json.loads((DEFAULT_RESULTS / "alerts.json").read_text(encoding="utf-8"))
        for a in alerts:
            d = get_alert_detail(a["알림ID"])
            self.assertEqual(len(d["affected_dates"]), a["일수"], a["알림ID"])
            self.assertTrue(all(d["period"]["start"] <= x <= d["period"]["end"] for x in d["affected_dates"]))
            self.assertEqual([x["date"] for x in d["daily_evidence"]], d["affected_dates"])
            self.assertEqual(d["comparison_text"], a["비교근거"])  # 같은 생성 결과의 문장
            self.assertEqual(d["build_id"], a["build_id"])

    def test_unit_corrected_dates_are_actual_rows(self):
        d = get_alert_detail("UNIT_CORRECTED-BR-PV03-2025-01-01")
        self.assertEqual(d["period"], {"start": "2025-01-01", "end": "2025-06-30"})
        span = (date(2025, 6, 30) - date(2025, 1, 1)).days + 1
        self.assertEqual(len(d["affected_dates"]), span - 1)  # 2025-04-17은 01에 행이 없어 제외
        self.assertNotIn("2025-04-17", d["affected_dates"])

    def test_unknown_alert(self):
        with self.assertRaises(AlertNotFoundError):
            get_alert_detail("NO-SUCH-ALERT")


@unittest.skipUnless(HAVE, "data/evidence/results 없음")
class ListAndIntegrity(unittest.TestCase):
    def test_filters(self):
        all_ = get_alert_list()
        self.assertEqual(all_["count"], len(json.loads((DEFAULT_RESULTS / "alerts.json").read_text(encoding="utf-8"))))
        sb = get_alert_list({"facility_id": "SB-PV01", "level": "확인 요청"})
        self.assertTrue(
            sb["count"] and all(i["facility_id"] == "SB-PV01" and i["level"] == "확인 요청" for i in sb["items"])
        )
        w = get_alert_list({"start": "2024-12-15", "end": "2024-12-15"})
        self.assertIn(CASE, [i["alert_id"] for i in w["items"]])
        self.assertTrue(all(i["period"]["start"] <= "2024-12-15" <= i["period"]["end"] for i in w["items"]))
        t = get_alert_list({"type": ["MISSING_ROW"]})
        self.assertEqual(sum(i["affected_days"] for i in t["items"]), 10)
        with self.assertRaises(ValueError):
            get_alert_list({"facilty": "SB-PV01"})

    def _copy(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        for f in ("build_info.json", "alerts.json", "gen_evidence_daily.jsonl", "facility_crosswalk.csv"):
            shutil.copy(DEFAULT_RESULTS / f, tmp)
        return Path(tmp)

    def test_build_id_mismatch_jsonl(self):
        d = self._copy()
        lines = (d / "gen_evidence_daily.jsonl").read_text(encoding="utf-8").splitlines()
        rec = json.loads(lines[5])
        rec["build_id"] = "other-build"
        lines[5] = json.dumps(rec, ensure_ascii=False)
        (d / "gen_evidence_daily.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        with self.assertRaises(BuildMismatchError):
            get_alert_detail(CASE, results_dir=d)

    def test_build_id_mismatch_alerts(self):
        d = self._copy()
        a = json.loads((d / "alerts.json").read_text(encoding="utf-8"))
        a[0]["build_id"] = "other-build"
        (d / "alerts.json").write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(BuildMismatchError):
            get_alert_list(results_dir=d)

    def test_missing_daily_record(self):
        d = self._copy()
        lines = [
            x
            for x in (d / "gen_evidence_daily.jsonl").read_text(encoding="utf-8").splitlines()
            if not ('"SB-PV01"' in x and '"2024-12-14"' in x)
        ]
        (d / "gen_evidence_daily.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        with self.assertRaises(EvidenceIntegrityError):
            get_alert_detail(CASE, results_dir=d)


class DefaultResultsPath(unittest.TestCase):
    """근거 폴더를 옮겼는데 기본 경로가 비면 위 조회 테스트는 건너뛰기만 한다. 그래서 기본 경로 자체를 확인한다."""

    def test_default_results_is_metadata_results(self):
        self.assertEqual(DEFAULT_RESULTS, ROOT / "data" / "evidence" / "results")
        self.assertTrue((DEFAULT_RESULTS / "gen_evidence_daily.jsonl").is_file())


if __name__ == "__main__":
    unittest.main()
