"""replay/tables.py: 리플레이 표 열 = 적재 표 provided.<같은 이름>(mapping.json·ETL)과 CSV 값 변환."""

from __future__ import annotations

import csv
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from watt_data.paths import find_data_dir, provided_files
from watt_data.replay.tables import SMP_HOURLY, TABLES, convert, hourly_values, row_values

DB_DIR = Path(__file__).resolve().parents[1] / "db"


def test_tables_follow_mapping():
    specs = {s["table"]: s for s in json.loads((DB_DIR / "mapping.json").read_text(encoding="utf-8"))}
    assert [t.name for t in TABLES] == [
        "generation_daily",
        "weather_daily",
        "smp_daily",
        "smp_hourly",
        "integrated_daily",
    ]
    for table in TABLES:
        assert table.keys[-1] == "정산시간" or "일자" in table.keys
        if table is not SMP_HOURLY:
            spec = specs[f"provided.{table.name}"]
            assert (list(spec["columns"].items()), list(spec["keys"])) == (list(table.columns), list(table.keys))
            assert spec["file"].startswith(f"{table.prefix}_")
    # source.py 가 쓰는 01 열
    assert {"설비ID", "일자", "설비용량_kW", "발전량_kWh", "단위보정", "발전량_원본_kWh"} <= set(TABLES[0].column_names)


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_real_headers_have_columns():
    files = provided_files()
    for table in TABLES:
        with files[table.prefix].open(encoding="utf-8-sig") as handle:
            header = next(csv.reader(handle))
        needed = (
            SMP_HOURLY.keys[:2] + tuple(f"{h:02}시" for h in range(1, 25))
            if table is SMP_HOURLY
            else table.column_names
        )
        assert set(needed) <= set(header), table.name


def test_hourly_matches_etl():
    """smp_hourly 는 mapping.json 이 아니라 ETL 안에서 만든다. 그 정의 문자열과 같아야 한다."""
    etl = (DB_DIR / "etl.py").read_text(encoding="utf-8")
    assert 'keys=["SMP지역", "일자", "정산시간"]' in etl
    assert 'columns={"SMP지역": "text", "일자": "date", "정산시간": "integer", "SMP": "numeric"}' in etl
    assert SMP_HOURLY.columns == (("SMP지역", "text"), ("일자", "date"), ("정산시간", "integer"), ("SMP", "numeric"))


def test_convert():
    assert convert(" ", "numeric") is None
    assert convert("2024-03-07", "date") == date(2024, 3, 7)
    assert convert("24", "integer") == 24
    assert convert("937.95", "numeric") == Decimal("937.95")
    assert convert("Y(÷1000)", "text") == "Y(÷1000)"
    for value, kind in (("1.5", "integer"), ("NaN", "numeric"), ("a\x00", "text")):
        with pytest.raises(ValueError):
            convert(value, kind)
    with pytest.raises(ValueError):
        convert(None, "text")


def test_row_and_hourly_values():
    smp = next(t for t in TABLES if t.name == "smp_daily")
    record = dict.fromkeys(smp.column_names, "") | {"일자": "2024-01-02", "SMP지역": "육지"}
    record |= {f"{h:02}시": str(100 + h) for h in range(1, 25)}
    hours = hourly_values(record)
    assert len(hours) == 24
    assert hours[0] == ("육지", date(2024, 1, 2), 1, Decimal("101"))
    assert hours[-1][2:] == (24, Decimal("124"))
    assert row_values(smp, record)[:2] == (date(2024, 1, 2), "육지")
    assert row_values(smp, record)[2:] == (None,) * 5
