"""근거 판정 규칙 검증. 원본은 건드리지 않고 임시 폴더와 작은 검증용 데이터만 쓴다.

실행: python3 -m unittest discover -s tests -v
제공 데이터 경로는 watt_data.paths.find_data_dir()(WATT_DATA_DIR → data/provided). 경로가 없으면 그 시나리오만 건너뛴다.
"""

import copy
import hashlib
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
from unittest import mock  # noqa: E402

from watt_data.evidence.presence import EvidenceSources, compare_source_presence, render_evidence_sentence  # noqa: E402
from watt_data.evidence.provided import (
    find_missing_days,
    index_daily,
    index_master,
    load_master,  # noqa: E402
    load_provided_daily,
    provided_state,
)
from watt_data.evidence.runs import (  # noqa: E402
    default_scopes,
    select_valid_run,
    selection_summary,
    validate_collection_run,
)
from watt_data.paths import find_data_dir  # noqa: E402

INPUT = find_data_dir() or Path("data/provided")
# 2026-10-21 제공 스냅샷의 누락 10일. 운영 로직에서는 쓰지 않고 결과 유지 확인용으로만 둔다.
KNOWN_MISSING_SNAPSHOT = {
    ("SB-PV01", "2024-08-07"),
    ("SB-PV01", "2024-08-08"),
    *{("SB-PV01", f"2024-12-{d}") for d in range(12, 18)},
    ("BR-PV03", "2025-04-17"),
    ("SB-PV02", "2025-12-11"),
}


# ---------- 작은 검증용 데이터 ----------
def master_rows():
    return [
        {"설비ID": "BR-PV01", "기간시작": "2024-12-01", "기간종료": "2024-12-05"},
        {"설비ID": "SB-PV01", "기간시작": "2024-12-03", "기간종료": "2024-12-05"},
    ]


def daily_row(fid, day, gen="100", raw=None, cap="525"):
    return {
        "설비ID": fid,
        "일자": day,
        "발전량_kWh": gen,
        "발전량_원본_kWh": raw if raw is not None else gen,
        "설비용량_kW": cap,
        "단위보정": "N",
        "발전량_이상플래그": "",
    }


def write_run(base, run_id, entries):
    """entries: [(file_tag, ext, content_bytes|None, http_status|None)] — content None이면 통신 실패 기록."""
    d = Path(base) / run_id
    d.mkdir(parents=True)
    manifest = []
    for tag, ext, content, status in entries:
        if content is None:
            manifest.append({"file": tag, "status": "network_error:ReadTimeout"})
            continue
        (d / f"{tag}.{ext}").write_bytes(content)
        manifest.append(
            {
                "file": tag,
                "http_status": status,
                "collected_at": "2026-10-21T00:00:00+00:00",
                "raw_sha256": hashlib.sha256(content).hexdigest(),
            }
        )
    (d / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return d


def sg_xml(items, code="00", total=None):
    body = "".join(
        "<item>"
        + f"<dgenYmd>{day}</dgenYmd><ipptGrp>{u.split(':')[0]}</ipptGrp><grp>{u.split(':')[1]}</grp>"
        + f"<ncodR>테스트</ncodR><qsum>{q}</qsum>"
        + "".join(f"<q{i:02d}>{q if i == 12 else 0}</q{i:02d}>" for i in range(1, 25))
        + "</item>"
        for u, day, q in items
    )
    tc = len(items) if total is None else total
    return (
        f"<response><header><resultCode>{code}</resultCode><resultMsg>m</resultMsg></header>"
        f"<body><items>{body}</items><totalCount>{tc}</totalCount></body></response>"
    ).encode()


def od_json(rows):
    return json.dumps({"data": rows, "currentCount": len(rows), "totalCount": len(rows)}, ensure_ascii=False).encode()


SG_UNITS = ["85E1:001", "85E1:003", "85E1:004", "85E3:001", "A801:001", "A801:002"]


def solargen_entries(month, items, code="00", fail_unit=None):
    out = []
    for u in SG_UNITS:
        tag = f"solargen_{u.replace(':', '_')}_{month}"
        if u == fail_unit:
            out.append((tag, "xml", None, None))
        else:
            out.append((tag, "xml", sg_xml([x for x in items if x[0] == u], code), 200))
    return out


def filedata_entries(rows_by_version):
    return [(f"gen_{v}_p01", "json", od_json(rows), 200) for v, rows in rows_by_version.items()]


class MissingDays(unittest.TestCase):
    def setUp(self):
        self.master = index_master(master_rows())
        rows = [daily_row("BR-PV01", f"2024-12-0{d}") for d in range(1, 6)]
        rows += [daily_row("SB-PV01", "2024-12-03"), daily_row("SB-PV01", "2024-12-05", gen="0")]
        self.f01 = index_daily(rows)

    def test_only_rows_absent_inside_period(self):
        self.assertEqual(find_missing_days(self.master, self.f01), {("SB-PV01", "2024-12-04")})

    def test_removed_row_is_detected(self):
        f = dict(self.f01)
        del f[("BR-PV01", "2024-12-02")]
        self.assertEqual(find_missing_days(self.master, f), {("SB-PV01", "2024-12-04"), ("BR-PV01", "2024-12-02")})

    def test_zero_row_is_not_missing(self):
        self.assertNotIn(("SB-PV01", "2024-12-05"), find_missing_days(self.master, self.f01))
        self.assertEqual(provided_state(self.f01[("SB-PV01", "2024-12-05")]), "0값")

    def test_value_state_names(self):
        self.assertEqual(provided_state(self.f01[("BR-PV01", "2024-12-01")]), "값 있음")
        self.assertEqual(provided_state(daily_row("BR-PV01", "2024-12-01", gen="-1")), "값 있음")
        self.assertEqual(provided_state(None), "행 없음")

    def test_blank_value_is_value_missing_not_row_missing(self):
        f = dict(self.f01)
        f[("BR-PV01", "2024-12-03")] = daily_row("BR-PV01", "2024-12-03", gen="")
        self.assertNotIn(("BR-PV01", "2024-12-03"), find_missing_days(self.master, f))
        self.assertEqual(provided_state(f[("BR-PV01", "2024-12-03")]), "값 결측")

    def test_outside_period_and_query_window(self):
        self.assertEqual(find_missing_days(self.master, self.f01, "2024-12-05", "2024-12-31"), set())
        self.assertEqual(
            find_missing_days(self.master, {}, "2024-12-05"), {("BR-PV01", "2024-12-05"), ("SB-PV01", "2024-12-05")}
        )

    def test_duplicate_and_bad_date_rejected(self):
        with self.assertRaises(ValueError):
            index_daily([daily_row("BR-PV01", "2024-12-01"), daily_row("BR-PV01", "2024-12-01")])
        with self.assertRaises(ValueError):
            index_daily([daily_row("BR-PV01", "2024/12/01")])
        with self.assertRaises(ValueError):
            index_daily([daily_row("BR-PV01", "2025-02-30")])

    @unittest.skipUnless((INPUT / "01_보령태양광_발전량_일별.csv").exists(), "제공 데이터 경로 없음")
    def test_current_snapshot_reproduces_known_10(self):
        master = load_master(INPUT / "00_설비마스터.csv")
        f01 = load_provided_daily(INPUT / "01_보령태양광_발전량_일별.csv")
        self.assertEqual(find_missing_days(master, f01), KNOWN_MISSING_SNAPSHOT)
        f = copy.copy(f01)
        del f[("BR-PV05", "2024-06-15")]
        self.assertEqual(find_missing_days(master, f), KNOWN_MISSING_SNAPSHOT | {("BR-PV05", "2024-06-15")})


class RunValidation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raw = Path(self.tmp.name)
        self.base = self.raw / "komipo_solar_regional"
        self.scope = default_scopes("2024-12-01", "2024-12-31")["solargen"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid_run(self):
        d = write_run(self.base, "20261021T000000Z", solargen_entries("202412", [("85E1:001", "2024-12-01", "10")]))
        v = validate_collection_run(d, self.scope)
        self.assertTrue(v["usable"], v["reasons"])
        self.assertEqual(v["scope"], {"required": 6, "covered": 6})

    def test_failed_latest_falls_back_and_says_so(self):
        write_run(self.base, "20261020T000000Z", solargen_entries("202412", []))
        write_run(self.base, "20261021T000000Z", solargen_entries("202412", [], fail_unit="85E1:001"))
        sel = select_valid_run(self.raw, self.scope)
        self.assertEqual(sel["status"], "fallback")
        self.assertEqual(sel["selected"]["run_id"], "20261020T000000Z")
        self.assertTrue(any("통신 실패" in r for r in sel["latest_reasons"]))

    def test_no_valid_run_is_unavailable(self):
        write_run(self.base, "20261021T000000Z", solargen_entries("202412", [], fail_unit="A801:002"))
        self.assertEqual(select_valid_run(self.raw, self.scope)["status"], "unavailable")

    def test_page_incomplete_and_hash_mismatch_fail(self):
        e = solargen_entries("202412", [])
        e[0] = (e[0][0], "xml", sg_xml([("85E1:001", "2024-12-01", "1")], total=2), 200)
        self.assertFalse(validate_collection_run(write_run(self.base, "20261021T000000Z", e), self.scope)["usable"])
        d = write_run(self.base, "20261022T000000Z", solargen_entries("202412", []))
        (d / "solargen_85E1_001_202412.xml").write_bytes(b"<changed/>")
        v = validate_collection_run(d, self.scope)
        self.assertFalse(v["usable"])
        self.assertTrue(any("해시 불일치" in r for r in v["reasons"]))

    def test_code_02_keeps_run_but_marks_cell(self):
        d = write_run(self.base, "20261021T000000Z", solargen_entries("202412", [], code="02"))
        v = validate_collection_run(d, self.scope)
        self.assertTrue(v["usable"])
        self.assertEqual({c["state"] for c in v["cells"].values()}, {"api_error"})

    def test_partial_run_is_not_reported_as_fully_ok(self):
        e = solargen_entries("202412", [])
        e[0] = (e[0][0], "xml", sg_xml([], code="02"), 200)
        write_run(self.base, "20261021T000000Z", e)
        rq = selection_summary(select_valid_run(self.raw, self.scope))["requests"]
        self.assertEqual((rq["required"], rq["recorded"], rq["ok"], rq["api_error"]), (6, 6, 5, 1))
        self.assertTrue(rq["partial"])
        self.assertEqual(rq["coverage_label"], "부분 확인 가능")

    def test_auth_error_code_fails_run(self):
        d = write_run(self.base, "20261021T000000Z", solargen_entries("202412", [], code="30"))
        self.assertFalse(validate_collection_run(d, self.scope)["usable"])

    def test_probe_folder_is_not_a_candidate(self):
        write_run(self.base, "20261021T000000Z", solargen_entries("202412", []))
        write_run(self.base, "20261021_probe", [])
        self.assertEqual(select_valid_run(self.raw, self.scope)["selected"]["run_id"], "20261021T000000Z")


class Presence(unittest.TestCase):
    OK = {"state": "ok", "run_id": "20261021T000000Z", "collected_at": "x", "fallback": False}
    SRC = {"family": "일별 실적 API", "compared_to": "01"}
    NO_ROW = {"state": "행 없음", "value": None, "capacity": None}

    def test_api_only_positive_value(self):
        c = compare_source_presence(
            "SB-PV01", "2024-12-13", self.NO_ROW, {"value": Decimal("123.4")}, self.OK, self.SRC
        )
        self.assertEqual(c["api_state"], "값 있음")
        self.assertIn("제공 데이터에는 행이 없으며 일별 실적 API에는 123.4 kWh로 기록됨", render_evidence_sentence([c]))

    def test_out_of_version_range_is_not_absence(self):
        c = compare_source_presence(
            "SB-PV02",
            "2025-12-11",
            self.NO_ROW,
            None,
            {**self.OK, "state": "out_of_scope"},
            {"family": "원본 파일데이터 API", "version": "20241231"},
        )
        s = render_evidence_sentence([c])
        self.assertEqual(c["api_state"], "대상 기간 밖")
        self.assertIn("비교 대상 기간 밖이라 확인 불가", s)
        self.assertNotIn("확인되지 않음", s)

    def test_normal_response_without_the_day(self):
        c = compare_source_presence("SB-PV01", "2024-12-13", self.NO_ROW, None, self.OK, self.SRC)
        self.assertEqual(c["api_state"], "미반환")
        self.assertIn("제공 데이터와 일별 실적 API 수집본에서 행이 확인되지 않음", render_evidence_sentence([c]))

    def test_incomplete_and_unsupported(self):
        c1 = compare_source_presence("BR-PV07", "2026-06-20", self.NO_ROW, None, {"state": "incomplete"}, self.SRC)
        c2 = compare_source_presence("BR-PV07", "2026-06-20", self.NO_ROW, None, {"state": "unsupported"}, self.SRC)
        self.assertIn("수집이 완료되지 않아 원천 행 유무 확인 불가", render_evidence_sentence([c1]))
        self.assertIn("대상 설비를 지원하지 않아 비교 불가", render_evidence_sentence([c2]))

    def test_same_days_are_grouped(self):
        cs = [
            compare_source_presence("SB-PV01", d, self.NO_ROW, None, self.OK, self.SRC)
            for d in ("2024-12-12", "2024-12-13")
        ]
        self.assertTrue(render_evidence_sentence(cs).startswith("(2일 모두 같음)"))


class EndToEnd(unittest.TestCase):
    """EvidenceSources: 임시 수집 폴더 → 판정 → 문장."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raw = Path(self.tmp.name)
        self.f01 = index_daily([daily_row("SB-PV01", "2024-12-12", "6908.569")])
        rows = [
            {"연월일": "2024-12-12", "발전설비": "신보령화력태양광", "설비용량": "2903", "발전량": "6908.569"},
            {"연월일": "2024-12-31", "발전설비": "신보령화력태양광", "설비용량": "2903", "발전량": "1"},
        ]
        old = [{"연월일": "2023-12-31", "발전설비": "보령태양광1호기", "설비용량": "525", "발전량": "1"}]
        write_run(
            self.raw / "komipo_filedata_15004239",
            "20261021T000000Z",
            filedata_entries({"20231231": old, "20241231": rows, "20250831": rows, "20260831": rows}),
        )

    def tearDown(self):
        self.tmp.cleanup()

    def sentence(self):
        es = EvidenceSources(self.raw, self.f01, ("2024-12-01", "2024-12-31"))
        return render_evidence_sentence(es.compare("SB-PV01", "2024-12-13"))

    def test_api_value_changes_evidence(self):
        base = self.raw / "komipo_solar_regional"
        write_run(base, "20261021T000000Z", solargen_entries("202412", []))
        self.assertIn("제공 데이터와 일별 실적 API 수집본에서 행이 확인되지 않음", self.sentence())
        write_run(base, "20261022T000000Z", solargen_entries("202412", [("A801:001", "2024-12-13", "500")]))
        s = self.sentence()
        self.assertIn("일별 실적 API에는 500 kWh로 기록됨", s)
        # 확정 범위(_20260831)는 미반환, 시작일이 미기재된 이전 버전은 범위 미확정
        self.assertIn("원본 파일데이터 API _20260831 버전 수집본에서 행이 확인되지 않음", s)
        self.assertIn(
            "원본 파일데이터 API _20241231·_20250831 버전의 적용 범위가 확정되지 않아 원천 행 유무 확인 불가", s
        )

    def test_scope_is_not_inferred_from_returned_rows(self):
        write_run(self.raw / "komipo_solar_regional", "20261021T000000Z", solargen_entries("202412", []))
        es = EvidenceSources(self.raw, self.f01, ("2024-12-01", "2024-12-31"))
        # _20260831 반환 행은 2024-12-31에서 끝나지만 확정 범위(~2026-08-31) 안이므로 미반환
        c = [x for x in es.compare("SB-PV01", "2025-01-05") if x["version"] == "20260831"][0]
        self.assertEqual(c["api_state"], "미반환")
        # 임시 종료일(_20241231) 이후는 대상 기간 밖(임시 범위)
        c = [x for x in es.compare("SB-PV01", "2025-01-05") if x["version"] == "20241231"][0]
        self.assertEqual((c["api_state"], c["provisional"]), ("대상 기간 밖", True))

    def test_row_outside_configured_scope_is_compared_with_warning(self):
        write_run(self.raw / "komipo_solar_regional", "20261021T000000Z", solargen_entries("202412", []))
        narrow = {"start": None, "end": "2024-12-20", "confirmed": False, "basis": "test"}
        with mock.patch.dict("watt_data.evidence.presence.FILEDATA_GEN_SCOPE", {"20241231": narrow}):
            es = EvidenceSources(
                self.raw, index_daily([daily_row("SB-PV01", "2024-12-31", "1")]), ("2024-12-01", "2024-12-31")
            )
        self.assertEqual(es.scope_warnings["20241231"]["rows_outside_scope"], 1)
        c = [x for x in es.compare("SB-PV01", "2024-12-31") if x["version"] == "20241231"][0]
        self.assertEqual((c["api_state"], c["match"]), ("값 있음", "일치"))

    def test_failed_recheck_is_shown(self):
        base = self.raw / "komipo_solar_regional"
        write_run(base, "20261020T000000Z", solargen_entries("202412", []))
        write_run(base, "20261021T000000Z", solargen_entries("202412", [], fail_unit="A801:001"))
        self.assertIn("최신 재점검 실패", self.sentence())

    def test_no_valid_solargen_run(self):
        self.assertIn("일별 실적 API 수집이 완료되지 않아 원천 행 유무 확인 불가", self.sentence())


if __name__ == "__main__":
    unittest.main()
