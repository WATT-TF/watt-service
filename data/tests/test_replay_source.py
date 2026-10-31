"""replay/source.py: 제공 00~04 → 날짜별 공개 행 (합성 입력)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from watt_data.replay import source
from watt_data.replay.tables import GENERATION, SMP, SMP_HOURLY, WEATHER

FACILITIES = [
    {"설비ID": "XB-PV01", "발전설비명_원본": "마바태양광", "사업현황_사업명": "(사업현황 미등재)",
     "기간시작": "2024-01-02", "기간종료": "2024-01-03"},
    {"설비ID": "XA-PV01", "발전설비명_원본": "가나태양광", "사업현황_사업명": "가나 태양광",
     "기간시작": "2024-01-01", "기간종료": "2024-01-03"},
]  # fmt: skip


def gen(fid, day, kwh="10", capacity="100", flag="N"):
    return {
        "설비ID": fid,
        "일자": day,
        "설비용량_kW": capacity,
        "발전량_kWh": kwh,
        "단위보정": flag,
        "발전량_원본_kWh": kwh,
    }


@pytest.fixture
def provided(replay_files):
    folder = replay_files(
        FACILITIES,
        generation=[gen("XA-PV01", "2024-01-01"), gen("XA-PV01", "2024-01-03", flag="Y(÷1000)"), gen("XB-PV01", "2024-01-02", "0")],
        weather=[{"ASOS지점": "235", "일자": d, "일조합_hr": "5"} for d in ("2023-12-31", "2024-01-01")],
        smp=[{"일자": "2024-01-01", "SMP지역": "육지", "SMP_주간평균_07to18": "120", "01시": "90"}],
    )  # fmt: skip
    return source.load(folder)


def test_facilities_and_span(provided):
    assert [f.facility_id for f in provided.facilities] == ["XA-PV01", "XB-PV01"]  # ID 순
    names = {f.facility_id: f.name for f in provided.facilities}
    assert names == {"XA-PV01": "가나 태양광", "XB-PV01": "마바태양광"}  # '('로 시작하면 원본 이름
    assert (provided.first_day, provided.last_day) == (date(2024, 1, 1), date(2024, 1, 3))  # 01 기준
    xb = provided.facilities[1]
    assert not xb.in_period(date(2024, 1, 1)) and xb.in_period(date(2024, 1, 2))
    assert [name[:3] for name in sorted(provided.sha256)] == ["00_", "01_", "02_", "03_", "04_"]
    assert all(len(digest) == 64 for digest in provided.sha256.values())


def test_day_rows(provided):
    day = date(2024, 1, 1)
    assert len(provided.day_rows(GENERATION, day)) == 1
    assert provided.day_rows(GENERATION, date(2024, 1, 2))[0][0] == "XB-PV01"
    assert provided.day_rows(WEATHER, date(2023, 12, 31))  # 행은 읽지만 리플레이 기간(01 첫날) 앞이라 공개하지 않는다
    assert len(provided.day_rows(SMP_HOURLY, day)) == 24
    assert provided.day_rows(SMP_HOURLY, day)[0][3] == Decimal("90")
    assert provided.day_rows(SMP, date(2024, 1, 2)) == []


def test_gen_rows(provided):
    rows = provided.gen_rows(date(2024, 1, 3))
    assert set(rows) == {"XA-PV01"} and rows["XA-PV01"].unit_corrected
    assert provided.gen_rows(date(2024, 1, 2))["XB-PV01"].generation_kwh == 0
    assert provided.gen_rows(date(2024, 1, 5)) == {}


def test_duplicate_row_is_error(replay_files):
    folder = replay_files(FACILITIES, generation=[gen("XA-PV01", "2024-01-01"), gen("XA-PV01", "2024-01-01")])
    with pytest.raises(ValueError, match="같은 설비·날짜"):
        source.load(folder)
