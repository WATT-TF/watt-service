"""query.frames: 1회 로드, 설비 정보·데이터 기간 (합성 CSV)."""

from datetime import date

import pytest

from watt_data.query import frames as frames_module
from watt_data.query.frames import Frames, load_frames

MASTER = (
    "설비ID,발전설비명_원본,사업현황_사업명,발전본부,설치유형_추정\n"
    "XA-PV01,가나태양광,가나 태양광,가본부,지상형\n"
    "XA-PV02,다라태양광,(사업현황 미등재),가본부,건물형\n"
)
GENERATION = (
    "설비ID,일자,발전량_kWh\n"
    "XA-PV01,2024-01-02,1\n"
    "XA-PV01,2024-01-01,2\n"
    "XA-PV02,2024-03-05,3\n"
    "XA-PV01,2024-01-31,\n"  # 값이 비어도 행이 있으면 데이터 기간에 든다
)


def _write(tmp_path):
    names = {
        "00": ("00_설비마스터.csv", MASTER),
        "01": ("01_보령태양광_발전량_일별.csv", GENERATION),
        "02": ("02_보령ASOS_일별집계.csv", "ASOS지점,일자\n"),
        "03": ("03_SMP_육지_일별집계_시간별포함.csv", "일자\n"),
        "04": ("04_통합_설비일별_발전x기상xSMP.csv", "설비ID,일자\n"),
    }
    for name, text in names.values():
        (tmp_path / name).write_text("﻿" + text, encoding="utf-8")
    return {prefix: tmp_path / name for prefix, (name, _) in names.items()}


def test_facilities_in_master_order_and_placeholder_project_dropped(tmp_path):
    frames = Frames(_write(tmp_path))
    first, second = frames.facilities
    assert (first.facility_id, first.project_name, first.headquarters) == ("XA-PV01", "가나 태양광", "가본부")
    assert second.project_name == "" and second.install_type == "건물형"


def test_facility_periods_from_generation_rows(tmp_path):
    frames = Frames(_write(tmp_path))
    assert frames.facility_periods == {
        "XA-PV01": (date(2024, 1, 1), date(2024, 1, 31)),
        "XA-PV02": (date(2024, 3, 5), date(2024, 3, 5)),
    }


def test_rows_are_read_once(tmp_path, monkeypatch):
    calls = []
    real = frames_module.read_csv
    monkeypatch.setattr(frames_module, "read_csv", lambda path: calls.append(path) or real(path))
    frames = Frames(_write(tmp_path))
    assert frames.generation is frames.generation
    assert frames.facility_periods  # 같은 행으로 계산(다시 읽지 않음)
    assert len(calls) == 1


def test_file_name_for_evidence(tmp_path):
    assert Frames(_write(tmp_path)).file_name("01") == "01_보령태양광_발전량_일별.csv"


def test_missing_prefix_rejected(tmp_path):
    files = _write(tmp_path)
    del files["03"]
    with pytest.raises(ValueError):
        Frames(files)


def test_load_frames_caches_per_directory(tmp_path):
    _write(tmp_path)
    assert load_frames(tmp_path) is load_frames(tmp_path)
