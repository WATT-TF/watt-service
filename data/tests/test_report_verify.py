"""운영보고서 검증 단계 — 합성 입력을 일부러 망가뜨려 단계별 실패(`stage`·`error_code`)를 확인한다(값은 지어낸 값).

입력 검사·04 행별 대조는 본문을 만들기 전에, 집계 연결 검사는 만든 뒤에 돈다. 걸리면 본문을 돌려주지 않는다.
"""

from __future__ import annotations

import csv
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from watt_data.report import AlertSnapshot, ReportCheckFailed, build_report_body
from watt_data.report.inputs import load_report_data
from watt_data.report.period import Window
from watt_data.report.verify import Scope, input_check

EMPTY = AlertSnapshot("monitoring", "TEST-LOAD", None, "test-rule", ())
END = date(2024, 5, 12)


def edit(report_dir: Path, prefix: str, change: Callable[[list[dict]], list[dict]]) -> None:
    path = next(report_dir.glob(f"{prefix}_*.csv"))
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields, rows = reader.fieldnames, list(reader)
    rows = change(rows)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def set_cell(facility_id: str | None, day: str, column: str, value: str):
    def change(rows):
        for row in rows:
            if row["일자"] == day and (facility_id is None or row["설비ID"] == facility_id):
                row[column] = value
        return rows

    return change


def fails(report_dir) -> ReportCheckFailed:
    with pytest.raises(ReportCheckFailed) as err:
        build_report_body("weekly", "2024-05-06", alerts=EMPTY, data_dir=report_dir)
    return err.value


def verification(report_dir) -> dict:
    doc = build_report_body("weekly", "2024-05-06", alerts=EMPTY, data_dir=report_dir)
    return {c["check"]: c for c in doc["verification"]}


def test_all_checks_pass_on_clean_input(report_dir):
    checks = verification(report_dir)
    for name in ("input_check", "row_check_04", "aggregate_check", "future_data_block"):
        assert checks[name]["result"] == "pass", name
    # 이번 주 + 전주 대상 설비 행(BR-PV06은 05-08부터, SB-PV01 05-08 행 없음)
    assert checks["input_check"]["detail"]["missing_rows"] == 1
    assert checks["row_check_04"]["detail"] == {"rows": 32, "mismatched": 0, "max_abs_diff_won": 0}
    assert checks["duplicate_key"]["result"] == "not_run"


def test_csv_hash_flags_files_that_differ_from_sha256sums(report_dir):
    """합성 파일은 제공 원본과 바이트가 달라 fail로 남는다(생성은 막지 않는다)."""
    check = verification(report_dir)["csv_hash"]
    assert check["result"] == "fail" and set(check["detail"]["files"].values()) == {"mismatch"}


# ---------- 입력 검사 ----------
def test_duplicate_generation_row(report_dir):
    edit(report_dir, "01", lambda rows: [*rows, dict(rows[0])])
    err = fails(report_dir)
    assert (err.stage, err.error_code, err.detail["file"]) == ("input_check", "duplicate_rows", "01")


def test_duplicate_smp_date(report_dir):
    edit(report_dir, "03", lambda rows: [*rows, *(dict(r) for r in rows if r["일자"] == "2024-05-08")])
    err = fails(report_dir)
    assert (err.stage, err.error_code, err.detail["file"]) == ("input_check", "duplicate_rows", "03")


def test_smp_blank_blocks(report_dir):
    edit(report_dir, "03", set_cell(None, "2024-05-08", "SMP_주간평균_07to18", ""))
    err = fails(report_dir)
    assert (err.stage, err.error_code, err.detail["dates"]) == ("input_check", "smp_missing", ["2024-05-08"])


def test_smp_blank_in_comparison_week_blocks(report_dir):
    edit(report_dir, "03", set_cell(None, "2024-05-01", "SMP_주간평균_07to18", ""))
    assert fails(report_dir).error_code == "smp_missing"


def test_smp_row_missing_blocks(report_dir):
    edit(report_dir, "03", lambda rows: [r for r in rows if r["일자"] != "2024-05-10"])
    assert fails(report_dir).error_code == "smp_missing"


def test_smp_not_a_number_blocks(report_dir):
    edit(report_dir, "03", set_cell(None, "2024-05-08", "SMP_주간평균_07to18", "abc"))
    assert (fails(report_dir).error_code, fails(report_dir).stage) == ("smp_invalid", "input_check")


def test_generation_not_a_number_blocks(report_dir):
    edit(report_dir, "01", set_cell("BR-PV01", "2024-05-08", "발전량_kWh", "abc"))
    assert fails(report_dir).error_code == "generation_invalid"


def test_blank_generation_counts_as_zero(report_dir):
    """README 66행: 결측 행은 합계에 0으로 넣는다(생성을 막지 않는다). 04도 같은 행을 비워 둔 경우."""
    edit(report_dir, "01", set_cell("BR-PV01", "2024-05-08", "발전량_kWh", ""))
    edit(report_dir, "04", set_cell("BR-PV01", "2024-05-08", "발전량_kWh", ""))
    edit(report_dir, "04", set_cell("BR-PV01", "2024-05-08", "추정정산액_원", "0"))
    checks = verification(report_dir)
    assert checks["input_check"]["detail"]["blank_generation_rows"] == 1
    assert checks["aggregate_check"]["result"] == "pass"


def test_rows_after_end_are_rejected_if_not_cut(report_dir):
    """본문은 잘라 둔 자료만 받지만, 잘리지 않은 자료가 들어오면 입력 검사가 막는다."""
    data = load_report_data(report_dir)  # 자르지 않음
    scope = Scope(("BR-PV01",), {"BR-PV01": date(2024, 4, 22)}, (Window(date(2024, 5, 6), END),), END)
    with pytest.raises(ReportCheckFailed) as err:
        input_check(data, scope)
    assert err.value.error_code == "rows_after_end"


# ---------- 04 행별 대조 ----------
def test_tie_row_uses_half_even(report_dir):
    """BR-PV01 2024-05-07: 발전량 × SMP가 정확히 .5로 끝나는 행. 04는 짝수 반올림 값이어야 통과한다."""
    gen = next(r for r in _rows(report_dir, "01") if r["설비ID"] == "BR-PV01" and r["일자"] == "2024-05-07")
    smp = next(r for r in _rows(report_dir, "03") if r["일자"] == "2024-05-07")
    product = Decimal(gen["발전량_kWh"]) * Decimal(smp["SMP_주간평균_07to18"])
    assert product % 1 == Decimal("0.5")
    half_up = int(product) + 1
    assert half_up % 2 == 1  # 사사오입이면 홀수, 짝수 반올림이면 그 아래 짝수
    assert verification(report_dir)["row_check_04"]["result"] == "pass"
    edit(report_dir, "04", set_cell("BR-PV01", "2024-05-07", "추정정산액_원", str(half_up)))
    err = fails(report_dir)
    assert (err.stage, err.error_code) == ("row_check_04", "row_mismatch")
    assert err.detail["items"] == [{"facility_id": "BR-PV01", "date": "2024-05-07", "fields": ["추정정산액"]}]
    assert err.detail["max_abs_diff_won"] == 1.0
    assert err.detail["note"] == "제공 파일 간 값 차이"


def test_settlement_off_by_one_won(report_dir):
    def bump(rows):
        for row in rows:
            if row["설비ID"] == "SB-PV01" and row["일자"] == "2024-05-02":  # 전주 행도 대조한다
                row["추정정산액_원"] = str(int(row["추정정산액_원"]) + 1)
        return rows

    edit(report_dir, "04", bump)
    err = fails(report_dir)
    assert (err.stage, err.error_code, err.detail["mismatched"]) == ("row_check_04", "row_mismatch", 1)


def test_04_smp_differs_from_03(report_dir):
    edit(report_dir, "04", set_cell("BR-PV01", "2024-05-09", "SMP_주간평균_07to18", "1"))
    err = fails(report_dir)
    assert "SMP" in err.detail["items"][0]["fields"]


def test_04_generation_differs_from_01(report_dir):
    edit(report_dir, "04", set_cell("SB-PV01", "2024-05-10", "발전량_kWh", "1.0"))
    assert "발전량" in fails(report_dir).detail["items"][0]["fields"]


def test_04_row_missing(report_dir):
    edit(
        report_dir, "04", lambda rows: [r for r in rows if not (r["설비ID"] == "BR-PV06" and r["일자"] == "2024-05-11")]
    )
    err = fails(report_dir)
    assert (err.stage, err.error_code) == ("row_check_04", "row_set_mismatch")
    assert err.detail["only_in_01"] == [{"facility_id": "BR-PV06", "date": "2024-05-11"}]


def _rows(report_dir: Path, prefix: str) -> list[dict]:
    path = next(report_dir.glob(f"{prefix}_*.csv"))
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))
