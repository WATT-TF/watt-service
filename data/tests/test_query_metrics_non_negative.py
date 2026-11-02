"""`NON_NEGATIVE_METRICS`가 제공 원본과 맞는지. 대체 판정의 "거르지 않는 조건"이 이 사실에 기댄다."""

import csv

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import metrics as m

WORDS = ("발전량_kWh", "이용률", "SMP_", "추정정산액", "적설")


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_columns_behind_non_negative_metrics_have_no_negative_value():
    checked = set()
    for path in find_data_dir().glob("0[134]_*.csv"):
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                for column, text in row.items():
                    if any(word in column for word in WORDS) and text not in ("", None):
                        try:
                            value = float(text)
                        except ValueError:
                            continue
                        assert value >= 0, (path.name, column, text)
                        checked.add(column)
    assert any("적설" in column for column in checked) and any("SMP_" in column for column in checked)
    assert any("발전량_kWh" in column for column in checked) and "이용률" in checked


def test_every_non_negative_metric_is_a_known_metric():
    assert set(m.NON_NEGATIVE_METRICS) <= set(m.METRICS)
