"""알림 전후 기간·동일 날짜 설비 비교 검증. 실제 생성 결과는 읽기만 하고, 입력 변조는 임시 복사본에서 한다."""

import json
import shutil
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
from watt_data.evidence.alert_compare import (
    InputMismatchError,
    InputNotFoundError,
    get_alert_facility_comparison,  # noqa: E402
    get_alert_period_comparison,
    segment_stats,
)
from watt_data.evidence.alert_query import DEFAULT_RESULTS, AlertNotFoundError  # noqa: E402
from watt_data.evidence.provided import index_daily, index_master, iter_days, load_provided_daily  # noqa: E402
from watt_data.paths import find_data_dir  # noqa: E402

HAVE = (DEFAULT_RESULTS / "build_info.json").exists() and "inputs" in json.loads(
    (DEFAULT_RESULTS / "build_info.json").read_text(encoding="utf-8")
)
# 비교 함수는 근거표를 만들 때와 바이트가 같은 제공 00·01이 있어야 한다. 원본이 없으면(예: CI) 건너뛴다.
HAVE = HAVE and find_data_dir() is not None
CASE = "MISSING_ROW-SB-PV01-2024-12-12"


def recorded_input(name):
    """조회 함수와 같은 순서로 입력을 찾는다: 제공 데이터 폴더(watt_data.paths), 없으면 build_info 기록 경로."""
    base = find_data_dir()
    if base:
        return Path(base) / name
    return Path(json.loads((DEFAULT_RESULTS / "build_info.json").read_text(encoding="utf-8"))["inputs"][name]["path"])


@unittest.skipUnless(
    HAVE, "data/evidence/results(입력 해시 포함) 없음 — data/src/watt_data/evidence/build.py 먼저 실행"
)
class PeriodComparison(unittest.TestCase):
    def test_missing_case_segments(self):
        p = get_alert_period_comparison(CASE)
        seg = {s["name"]: s for s in p["segments"]}
        self.assertEqual((seg["before"]["start"], seg["before"]["end"]), ("2024-12-05", "2024-12-11"))
        self.assertEqual((seg["event"]["start"], seg["event"]["end"]), ("2024-12-12", "2024-12-17"))
        self.assertEqual((seg["after"]["start"], seg["after"]["end"]), ("2024-12-18", "2024-12-24"))
        ev = seg["event"]
        self.assertEqual((ev["expected_days"], ev["valid_days"]), (6, 0))
        self.assertIsNone(ev["sum_kwh"])  # 0이 아니라 null
        self.assertFalse(ev["sum_complete"])
        self.assertIn("값이 있는 날이 없음", ev["not_comparable_reason"])
        self.assertTrue(all(d["in_alert"] and d["generation_kwh"] is None for d in ev["days"]))
        # 이전·이후 합계는 01에서 직접 더한 값과 같음(0값 포함)
        f01 = load_provided_daily(recorded_input("01_보령태양광_발전량_일별.csv"))
        for name in ("before", "after"):
            s = seg[name]
            want = sum(Decimal(f01[("SB-PV01", d)]["발전량_kWh"]) for d in iter_days(s["start"], s["end"]))
            self.assertEqual(Decimal(repr(s["sum_kwh"])), want)
            self.assertEqual((s["expected_days"], s["valid_days"], s["sum_complete"]), (7, 7, True))
        self.assertEqual(seg["after"]["status_counts"].get("0값"), 1)
        self.assertTrue(all(v["matches_build"] for v in p["input_check"].values()))
        self.assertNotIn("change_rate", json.dumps(p))  # 증감률 계산 없음

    def test_alert_range_with_gap(self):
        p = get_alert_period_comparison("UNIT_CORRECTED-BR-PV03-2025-01-01", days=3)
        ev = [s for s in p["segments"] if s["name"] == "event"][0]
        self.assertEqual((ev["calendar_days"], ev["expected_days"], ev["valid_days"]), (181, 181, 180))
        gap = [d for d in ev["days"] if d["date"] == "2025-04-17"][0]
        self.assertEqual((gap["in_alert"], gap["status"]), (False, "행 없음"))
        self.assertFalse(ev["sum_complete"])
        self.assertIn("일부 날짜", ev["not_comparable_reason"])

    def test_bad_days_and_unknown_alert(self):
        with self.assertRaises(ValueError):
            get_alert_period_comparison(CASE, days=0)
        with self.assertRaises(AlertNotFoundError):
            get_alert_period_comparison("NO-SUCH")

    def test_input_hash_mismatch(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        for n in ("00_설비마스터.csv", "01_보령태양광_발전량_일별.csv"):
            shutil.copy(recorded_input(n), tmp)
        f = Path(tmp) / "01_보령태양광_발전량_일별.csv"
        f.write_bytes(f.read_bytes() + b"\n")
        with self.assertRaises(InputMismatchError):
            get_alert_period_comparison(CASE, input_dir=tmp)
        with self.assertRaises(InputNotFoundError):
            get_alert_period_comparison(CASE, input_dir=tmp + "/nowhere")


@unittest.skipUnless(HAVE, "data/evidence/results(입력 해시 포함) 없음")
class FacilityComparison(unittest.TestCase):
    def test_missing_case(self):
        c = get_alert_facility_comparison(CASE)
        self.assertEqual(c["dates"], [f"2024-12-{x}" for x in range(12, 18)])
        fac = {f["facility_id"]: f for f in c["facilities"]}
        self.assertEqual(len(fac), 8)
        self.assertTrue(fac["SB-PV01"]["is_alert_facility"])
        self.assertEqual(fac["SB-PV01"]["status_counts"], {"행 없음": 6})
        self.assertIsNone(fac["SB-PV01"]["sum_kwh"])
        for fid in ("BR-PV06", "BR-PV07"):  # 2026-04 시작 설비 → 누락이 아니라 기간 밖
            self.assertEqual(fac[fid]["status_counts"], {"설비 기간 밖": 6})
            self.assertEqual(fac[fid]["expected_days"], 0)
        for d in c["by_date"]:
            self.assertEqual(d["facilities_by_status"]["행 없음"], ["SB-PV01"])
        self.assertIn("공통 원인이라고 판정하지 않음", " ".join(c["limitations"]))


class SegmentRules(unittest.TestCase):
    """설비 기간 경계·값 결측 규칙(작은 검증용 데이터)."""

    def test_outside_period_and_value_missing(self):
        master = index_master([{"설비ID": "X", "기간시작": "2024-01-03", "기간종료": "2024-01-05"}])
        row = lambda d, g: {
            "설비ID": "X",
            "일자": d,
            "발전량_kWh": g,
            "발전량_원본_kWh": g,
            "설비용량_kW": "10",
            "단위보정": "N",
            "발전량_이상플래그": "",
        }
        f01 = index_daily([row("2024-01-03", "5"), row("2024-01-04", "")])
        s = segment_stats("X", list(iter_days("2024-01-01", "2024-01-06")), master, f01)
        self.assertEqual(s["status_counts"], {"설비 기간 밖": 3, "값 있음": 1, "값 결측": 1, "행 없음": 1})
        self.assertEqual((s["expected_days"], s["valid_days"], s["sum_kwh"], s["sum_complete"]), (3, 1, 5, False))


if __name__ == "__main__":
    unittest.main()
