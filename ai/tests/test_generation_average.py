"""Generation questions: operation x grouping, from the question text to the final answer.

Synthetic inputs only, except the CLI test that reads the supplied 01 CSV and recomputes the
expectation independently with csv + Decimal. Expected values are written out by hand from the
rows below, so the tests never reuse the calculation under test to build their expectations.
"""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pytest

from watt_ai.core import cli as run_batch
from watt_data.paths import find_data_dir, provided_files

pytestmark = pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")

ROOT = Path(__file__).resolve().parents[2]
HEADER_00 = "설비ID,발전설비명_원본,사업현황_사업명"
HEADER_01 = (
    "설비ID,발전설비명_원본,발전본부,설치유형_추정,일자,설비용량_kW,발전량_kWh,이용률,"
    "단위보정,발전량_원본_kWh,발전량_이상플래그"
)
VALID = {"schema_ok": True, "figures_traceable": True, "caveats_applied": True, "rule_errors": []}


def _row(facility: str, day: str, kwh: str) -> str:
    return f"{facility},plant {facility},hq,ground,{day},100,{kwh},0.1,N,{kwh},"


def _inputs(tmp_path: Path, rows: list[str], header: str = HEADER_01, smp: list[str] | None = None) -> dict[str, Path]:
    files = {
        "00": tmp_path / "00_master.csv",
        "01": tmp_path / "01_generation.csv",
        "02": tmp_path / "02_weather.csv",
        "03": tmp_path / "03_smp.csv",
        "04": tmp_path / "04_joined.csv",
    }
    files["00"].write_text(f"{HEADER_00}\nBR-PV01,plant one,\nBR-PV03,plant three,\n", encoding="utf-8")
    files["01"].write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    for key in ("02", "04"):
        files[key].write_text("일자\n", encoding="utf-8")
    files["03"].write_text("\n".join(["일자,SMP지역,SMP_주간평균_07to18", *(smp or [])]) + "\n", encoding="utf-8")
    return files


@pytest.fixture
def answer_for(tmp_path, monkeypatch):
    def run(rows: list[str], question: str, header: str = HEADER_01, smp: list[str] | None = None) -> dict | None:
        files = _inputs(tmp_path, rows, header, smp)
        monkeypatch.setattr(run_batch, "_data_files", lambda: files)
        return run_batch.grounded_answer("t-avg", question, 0.0)

    return run


ONE_FACILITY = [
    _row("BR-PV01", "2024-07-01", "10"),
    _row("BR-PV01", "2024-07-02", "20"),
    _row("BR-PV01", "2024-07-03", "60"),
]
AVERAGE_Q = "BR-PV01의 2024-07-01부터 2024-07-03까지 하루 평균 발전량을 알려줘"
SUM_Q = "BR-PV01의 2024-07-01부터 2024-07-03까지 발전량 합계를 알려줘"
TWO_MONTHS = ONE_FACILITY + [
    _row("BR-PV01", "2024-08-01", "0"),  # recorded zero counts
    # 2024-08-02 has no row: not filled with zero
    _row("BR-PV01", "2024-08-03", ""),  # unobserved value: excluded from the mean
    _row("BR-PV01", "2024-08-04", "40"),
]


def _only_figure(answer: dict) -> dict:
    assert answer["validation"] == VALID
    assert len(answer["figures"]) == 1
    return answer["figures"][0]


def _table(answer: dict) -> list[tuple]:
    assert answer["validation"] == VALID
    return [(f["name"], f["value"], f.get("period_start"), f.get("period_end")) for f in answer["figures"]]


def test_average_question_returns_daily_mean_with_matching_formula(answer_for):
    answer = answer_for(ONE_FACILITY, AVERAGE_Q)
    figure = _only_figure(answer)
    assert answer["status"] == "answered"
    assert figure["value"] == 30.0  # (10 + 20 + 60) / 3 days
    assert figure["name"] == "daily_generation_average"
    assert figure["formula"] == "average(generation)"
    assert figure["unit"] == "kWh"
    assert (figure["facility_id"], figure["period_start"], figure["period_end"]) == (
        "BR-PV01",
        "2024-07-01",
        "2024-07-03",
    )
    assert "30.0" in answer["answer_summary"] and "90" not in answer["answer_summary"]


def test_total_question_keeps_period_sum(answer_for):
    figure = _only_figure(answer_for(ONE_FACILITY, SUM_Q))
    assert figure["value"] == 90.0
    assert (figure["name"], figure["formula"]) == ("generation_kwh", "sum(generation)")


def test_all_facility_average_is_mean_of_daily_totals(answer_for):
    rows = ONE_FACILITY + [_row("BR-PV03", d, "5") for d in ("2024-07-01", "2024-07-02", "2024-07-03")]
    figure = _only_figure(answer_for(rows, "2024-07-01부터 2024-07-03까지 하루 평균 발전량을 알려줘"))
    assert figure["value"] == 35.0  # daily totals 15, 25, 65
    assert "facility_id" not in figure


def test_zero_day_counts_and_missing_day_is_not_interpolated(answer_for):
    rows = [_row("BR-PV01", "2024-07-01", "0"), _row("BR-PV01", "2024-07-03", "30")]
    answer = answer_for(rows, AVERAGE_Q)
    figure = _only_figure(answer)
    assert figure["value"] == 15.0  # (0 + 30) / 2 observed days; 07-02 has no row
    assert {"ZERO_OR_MISSING_DAYS", "MISSING_REQUESTED_DATES"} <= set(answer["data_caveats"])


def test_single_day_average_equals_that_day(answer_for):
    figure = _only_figure(answer_for(ONE_FACILITY, "BR-PV01의 2024-07-02부터 2024-07-02까지 하루 평균 발전량을 알려줘"))
    assert figure["value"] == 20.0
    assert (figure["name"], figure["formula"]) == ("daily_generation_average", "average(generation)")


def test_monthly_daily_average_per_month_with_its_own_period(answer_for):
    answer = answer_for(TWO_MONTHS, "BR-PV01의 2024-07-01부터 2024-08-31까지 월별 하루 평균 발전량을 알려줘")
    assert answer["status"] == "answered"
    assert _table(answer) == [
        ("2024-07", 30.0, "2024-07-01", "2024-07-31"),  # 3 observed days
        ("2024-08", 20.0, "2024-08-01", "2024-08-31"),  # (0 + 40) / 2 observed days
    ]
    assert {f["formula"] for f in answer["figures"]} == {"average(generation) by month"}
    assert {f["unit"] for f in answer["figures"]} == {"kWh"}
    assert {f["facility_id"] for f in answer["figures"]} == {"BR-PV01"}
    assert {"ZERO_OR_MISSING_DAYS", "UNOBSERVED_GENERATION", "MISSING_REQUESTED_DATES"} <= set(answer["data_caveats"])


def test_monthly_total_keeps_sums(answer_for):
    answer = answer_for(TWO_MONTHS, "BR-PV01의 2024-07-01부터 2024-08-31까지 월별 발전량 합계를 알려줘")
    assert _table(answer) == [
        ("2024-07", 90.0, "2024-07-01", "2024-07-31"),
        ("2024-08", 40.0, "2024-08-01", "2024-08-31"),
    ]
    assert {f["formula"] for f in answer["figures"]} == {"sum(generation) by month"}


def test_monthly_daily_average_over_several_facilities(answer_for):
    rows = TWO_MONTHS + [_row("BR-PV03", d, "5") for d in ("2024-07-01", "2024-07-02", "2024-07-03")]
    answer = answer_for(rows, "2024-07-01부터 2024-08-31까지 월별 하루 평균 발전량을 알려줘")
    # July daily totals 15, 25, 65 -> 35; August only BR-PV01 -> 20
    assert [(f["name"], f["value"]) for f in answer["figures"]] == [("2024-07", 35.0), ("2024-08", 20.0)]
    assert all("facility_id" not in f for f in answer["figures"])


def test_monthly_daily_average_with_unit_corrected_rows(answer_for):
    # Raw-value column before any name column, so this checks the grouping math on flagged rows.
    header = "설비ID,일자,발전량_kWh,단위보정,발전량_원본_kWh,이용률,설비용량_kW"
    rows = [
        "BR-PV01,2024-12-31,5,N,5,0.1,100",
        "BR-PV01,2025-01-01,1.5,Y(÷1000),1500,0.1,100",
        "BR-PV01,2025-01-02,2.5,Y(÷1000),2500,0.1,100",
    ]
    answer = answer_for(rows, "BR-PV01의 2024-12-31부터 2025-01-02까지 월별 하루 평균 발전량을 알려줘", header)
    assert [(f["name"], f["value"]) for f in answer["figures"]] == [("2024-12", 5.0), ("2025-01", 2.0)]
    assert "UNIT_CORRECTED_2025H1" in answer["data_caveats"]


def test_weekly_and_daily_groupings(answer_for):
    rows = ONE_FACILITY + [_row("BR-PV01", "2024-07-08", "40")]
    weekly = answer_for(rows, "BR-PV01의 2024-07-01부터 2024-07-08까지 주별 하루 평균 발전량을 알려줘")
    assert _table(weekly) == [
        ("2024-W27", 30.0, "2024-07-01", "2024-07-07"),
        ("2024-W28", 40.0, "2024-07-08", "2024-07-08"),
    ]
    daily = answer_for(rows, "BR-PV01의 2024-07-01부터 2024-07-02까지 일별 평균 발전량을 알려줘")
    assert _table(daily) == [
        ("2024-07-01", 10.0, "2024-07-01", "2024-07-01"),
        ("2024-07-02", 20.0, "2024-07-02", "2024-07-02"),
    ]


def test_grouping_without_a_data_contract_is_not_answered(answer_for):
    # Seasons have no boundaries in the data contract: no answer instead of a different calculation.
    assert answer_for(TWO_MONTHS, "BR-PV01의 2024-07-01부터 2024-08-31까지 여름 하루 평균 발전량을 알려줘") is None


@pytest.mark.parametrize(
    "question",
    [
        "BR-PV01의 2024-09-01부터 2024-09-02까지 하루 평균 발전량을 알려줘",
        "BR-PV01의 2024-09-01부터 2024-09-02까지 발전량 합계를 알려줘",
    ],
)
def test_requested_dates_without_rows_are_partial_not_zero(answer_for, question):
    answer = answer_for(ONE_FACILITY, question)
    assert answer["status"] == "partial"
    assert answer["figures"] == []
    assert answer["data_caveats"] == ["MISSING_REQUESTED_DATES"]
    assert [e["row_count"] for e in answer["evidence"]] == [0]
    assert answer["validation"] == VALID


@pytest.mark.parametrize("year,flag,raw", [("2024", "N", ""), ("2025", "Y(÷1000)", "")])
@pytest.mark.parametrize(
    "ask",
    [
        "BR-PV01의 {y}-03-01부터 {y}-03-02까지 발전량 합계를 알려줘",
        "BR-PV01의 {y}-03-01부터 {y}-03-02까지 하루 평균 발전량을 알려줘",
        "BR-PV01의 {y}-03-01부터 {y}-03-31까지 월별 하루 평균 발전량을 알려줘",
        "BR-PV01의 {y}-03-01부터 {y}-03-02까지 추정 정산액을 알려줘",
        "{y}-03-01부터 {y}-03-02까지 발전량 순위 알려줘",
    ],
)
def test_rows_without_any_observed_value_are_partial_not_zero(answer_for, tmp_path, year, flag, raw, ask):
    # Rows exist but every generation value is blank: no figure, never a zero, in or out of 2025H1.
    rows = [f"BR-PV01,plant BR-PV01,hq,ground,{year}-03-0{d},100,,0.1,{flag},{raw}," for d in (1, 2)]
    answer = answer_for(rows, ask.format(y=year), smp=[f"{year}-03-0{d},육지,100" for d in (1, 2)])
    assert answer is not None
    assert (answer["status"], answer["figures"]) == ("partial", [])
    assert "UNOBSERVED_GENERATION" in answer["data_caveats"]
    assert set(answer["data_caveats"]) <= {"UNOBSERVED_GENERATION", "MISSING_REQUESTED_DATES"}
    assert answer["validation"] == VALID


def test_cli_monthly_average_matches_explicit_csv_columns(tmp_path):
    # 2024 only: outside the 2025H1 correction period handled by a separate change.
    question = "BR-PV01의 2024-07-01부터 2024-08-31까지 월별 하루 평균 발전량을 알려줘"
    (tmp_path / "in.jsonl").write_text(
        json.dumps({"query_id": "t-cli-month", "question": question}, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "run_batch.py"),
            "--input",
            str(tmp_path / "in.jsonl"),
            "--output",
            str(tmp_path / "out"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    answer = json.loads((tmp_path / "out" / "t-cli-month.json").read_text(encoding="utf-8"))
    expected = defaultdict(list)
    with open(provided_files()["01"], encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["설비ID"] == "BR-PV01" and "2024-07-01" <= row["일자"] <= "2024-08-31" and row["발전량_kWh"] != "":
                expected[row["일자"][:7]].append(Decimal(row["발전량_kWh"]))
    assert [f["name"] for f in answer["figures"]] == sorted(expected)
    for figure in answer["figures"]:
        values = expected[figure["name"]]
        assert abs(Decimal(repr(figure["value"])) - sum(values) / len(values)) < Decimal("1e-9")
        assert (figure["unit"], figure["formula"], figure["facility_id"]) == (
            "kWh",
            "average(generation) by month",
            "BR-PV01",
        )
