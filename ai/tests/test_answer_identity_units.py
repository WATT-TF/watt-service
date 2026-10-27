"""Ranked answers keep each item's own identity; utilization leaves the runtime in percent.

Synthetic inputs, hand-written expectations, question text through to the final answer.
"""

from __future__ import annotations

import pytest

from watt_ai.core import cli as run_batch
from watt_data.paths import find_data_dir
from watt_data.query.calculations import average_utilization

pytestmark = pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")

HEADER_00 = "설비ID,발전설비명_원본,사업현황_사업명"
HEADER_01 = (
    "설비ID,발전설비명_원본,발전본부,설치유형_추정,일자,설비용량_kW,발전량_kWh,이용률,"
    "단위보정,발전량_원본_kWh,발전량_이상플래그"
)
VALID = {"schema_ok": True, "figures_traceable": True, "caveats_applied": True, "rule_errors": []}


def _row(facility: str, day: str, kwh: str, ratio: str = "0.1") -> str:
    return f"{facility},plant {facility},hq,ground,{day},100,{kwh},{ratio},N,{kwh},"


@pytest.fixture
def answer_for(tmp_path, monkeypatch):
    def run(rows: list[str], question: str) -> dict | None:
        files = {key: tmp_path / f"{key}_input.csv" for key in ("00", "01", "02", "03", "04")}
        files["00"].write_text(
            f"{HEADER_00}\nBR-PV01,plant one,\nBR-PV03,plant three,\nSB-PV01,plant five,\n", encoding="utf-8"
        )
        files["01"].write_text("\n".join([HEADER_01, *rows]) + "\n", encoding="utf-8")
        for key in ("02", "03", "04"):
            files[key].write_text("일자\n", encoding="utf-8")
        monkeypatch.setattr(run_batch, "_data_files", lambda: files)
        return run_batch.grounded_answer("t-id", question, 0.0)

    return run


THREE = [
    _row("BR-PV01", "2024-07-01", "10"),
    _row("BR-PV01", "2024-07-02", "20"),
    _row("BR-PV03", "2024-07-01", "50"),
    _row("SB-PV01", "2024-07-01", "5"),
    _row("SB-PV01", "2024-07-02", "5"),
]


def _ranked(answer: dict) -> list[tuple]:
    assert answer["status"] == "answered" and answer["validation"] == VALID
    return [(f["name"], f.get("facility_id"), f["value"]) for f in answer["figures"]]


def test_all_facility_ranking_keeps_each_facility_id(answer_for):
    answer = answer_for(THREE, "2024-07-01부터 2024-07-02까지 발전량 순위 알려줘")
    assert _ranked(answer) == [("rank_1", "BR-PV03", 50.0), ("rank_2", "BR-PV01", 30.0), ("rank_3", "SB-PV01", 10.0)]
    assert {f["formula"] for f in answer["figures"]} == {"rank(sum(generation)) by facility"}
    assert {(f["period_start"], f["period_end"]) for f in answer["figures"]} == {("2024-07-01", "2024-07-02")}


def test_one_named_facility_ranks_all_without_relabelling(answer_for):
    answer = answer_for(THREE, "BR-PV01의 2024-07-01부터 2024-07-02까지 발전량 순위 알려줘")
    assert _ranked(answer) == [("rank_1", "BR-PV03", 50.0), ("rank_2", "BR-PV01", 30.0), ("rank_3", "SB-PV01", 10.0)]


def test_two_named_facilities_rank_only_among_them(answer_for):
    answer = answer_for(THREE, "BR-PV01과 SB-PV01의 2024-07-01부터 2024-07-02까지 발전량 순위 알려줘")
    assert _ranked(answer) == [("rank_1", "BR-PV01", 30.0), ("rank_2", "SB-PV01", 10.0)]


def test_ties_are_ordered_by_facility_id_with_distinct_ranks(answer_for):
    rows = [
        _row("SB-PV01", "2024-07-01", "30"),
        _row("BR-PV03", "2024-07-01", "30"),
        _row("BR-PV01", "2024-07-01", "1"),
    ]
    answer = answer_for(rows, "2024-07-01부터 2024-07-01까지 발전량 순위 알려줘")
    assert _ranked(answer) == [("rank_1", "BR-PV03", 30.0), ("rank_2", "SB-PV01", 30.0), ("rank_3", "BR-PV01", 1.0)]


def test_month_ranking_for_one_facility_keeps_each_month(answer_for):
    rows = [
        _row("BR-PV01", "2024-07-01", "10"),
        _row("BR-PV01", "2024-07-02", "80"),
        _row("BR-PV01", "2024-08-01", "40"),
        _row("BR-PV01", "2024-09-01", "100"),
        _row("BR-PV03", "2024-08-01", "999"),  # other facility: not counted
    ]
    answer = answer_for(rows, "BR-PV01의 2024-07-01부터 2024-09-30까지 월별 발전량 순위 알려줘")
    assert _ranked(answer) == [
        ("rank_1_2024-09", "BR-PV01", 100.0),
        ("rank_2_2024-07", "BR-PV01", 90.0),
        ("rank_3_2024-08", "BR-PV01", 40.0),
    ]
    periods = [(f["period_start"], f["period_end"]) for f in answer["figures"]]
    assert periods == [("2024-09-01", "2024-09-30"), ("2024-07-01", "2024-07-31"), ("2024-08-01", "2024-08-31")]
    assert {f["formula"] for f in answer["figures"]} == {"rank(sum(generation)) by month"}


UTILIZATION_Q = "BR-PV01의 2024-07-01부터 2024-07-03까지 이용률 평균 알려줘"


def test_utilization_ratio_is_reported_once_in_percent(answer_for, tmp_path):
    rows = [
        _row("BR-PV01", "2024-07-01", "240", "0.1"),
        _row("BR-PV01", "2024-07-02", "480", "0.2"),
        _row("BR-PV01", "2024-07-03", "0", "0"),
    ]
    answer = answer_for(rows, UTILIZATION_Q)
    figure = answer["figures"][0]
    assert answer["validation"] == VALID
    assert (figure["value"], figure["unit"]) == (pytest.approx(10.0), "%")  # mean ratio 0.1 -> 10 %
    assert figure["formula"] == "average(utilization) x 100"
    assert {"CAPACITY_FACTOR_SIMPLE", "ZERO_OR_MISSING_DAYS"} <= set(answer["data_caveats"])
    # The calculation itself keeps the 01 ratio; only the answer converts it.
    assert average_utilization(
        tmp_path / "01_input.csv", "2024-07-01", "2024-07-03", ["BR-PV01"]
    ).value == pytest.approx(0.1)


def test_missing_ratio_falls_back_to_capacity_and_is_still_percent(answer_for):
    # 240 kWh / 100 kW / 24 h = 0.1 for the blank ratio; mean of 0.1 and 0.3 -> 20 %
    rows = [_row("BR-PV01", "2024-07-01", "240", ""), _row("BR-PV01", "2024-07-02", "720", "0.3")]
    figure = answer_for(rows, UTILIZATION_Q)["figures"][0]
    assert (figure["value"], figure["unit"]) == (pytest.approx(20.0), "%")
