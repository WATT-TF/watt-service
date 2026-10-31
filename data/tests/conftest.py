"""data 테스트 공용: 합성 제공 CSV로 `Frames`를 만든다(실제 공개 질문·값 없음)."""

from __future__ import annotations

import csv
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from watt_data.query import metrics
from watt_data.query.frames import Frames

MASTER_HEADER = "설비ID,발전설비명_원본,사업현황_사업명,발전본부,설치유형_추정"
SMP_COLUMNS = ("SMP_주간평균_07to18", "SMP_일가중평균_KPX", "SMP_단순평균", "SMP_최대", "SMP_최소")
SMP_HEADER = "일자," + ",".join(SMP_COLUMNS)
# 02 기상 열: 지표 표에서 읽는다. 표의 열 이름이 실제 파일과 맞는지는 실제 데이터 테스트(needs_data)가 확인한다
WEATHER_COLUMNS = tuple(metric.column for metric in metrics.WEATHER_OUTPUT_METRICS if metric.column)
WEATHER_HEADER = "ASOS지점,일자," + ",".join(WEATHER_COLUMNS)
GEN_HEADER = "설비ID,발전설비명_원본,발전본부,설치유형_추정,일자,설비용량_kW,발전량_kWh,이용률,단위보정,발전량_원본_kWh,발전량_이상플래그"
# 합성 설비 3기: 가본부 2기(지상형·건물형), 나본부 1기
MASTER_ROWS = (
    "XA-PV01,가나태양광,가나 태양광,가본부,지상형",
    "XA-PV02,다라태양광,(사업현황 미등재),가본부,건물형",
    "XB-PV01,마바태양광,마바 태양광,나본부,지상형",
)
FILES = {
    "00": "00_설비마스터.csv",
    "01": "01_보령태양광_발전량_일별.csv",
    "02": "02_보령ASOS_일별집계.csv",
    "03": "03_SMP_육지_일별집계_시간별포함.csv",
    "04": "04_통합_설비일별_발전x기상xSMP.csv",
}


def _gen_row(
    facility_id: str, day: str, kwh: str, flag: str = "N", raw: str | None = None, capacity: str = "100"
) -> str:
    """01 한 행. `raw`를 생략하면 보정 행(Y)은 kwh×1000, 아니면 kwh."""
    if raw is None:
        raw = kwh if not flag.startswith("Y") or kwh == "" else repr(float(kwh) * 1000)
    return f"{facility_id},이름,본부,지상형,{day},{capacity},{kwh},0.1,{flag},{raw},"


@pytest.fixture
def make_frames(tmp_path) -> Callable[..., Frames]:
    def build(generation_rows: Sequence[str], smp_rows: Sequence[str] = (), weather_rows: Sequence[str] = ()) -> Frames:
        """`smp_rows`: 03 행(`smp_row` 또는 "일자,SMP_주간평균" 앞쪽 열만), `weather_rows`: 02 행(`weather_row`)."""
        texts = {
            "00": "\n".join((MASTER_HEADER, *MASTER_ROWS)),
            "01": "\n".join((GEN_HEADER, *generation_rows)),
            "02": "\n".join((WEATHER_HEADER, *weather_rows)),
            "03": "\n".join((SMP_HEADER, *smp_rows)),
            "04": "설비ID,일자",
        }
        paths = {}
        for prefix, name in FILES.items():
            path = tmp_path / name
            path.write_text("\ufeff" + texts[prefix] + "\n", encoding="utf-8")
            paths[prefix] = path
        return Frames(paths)

    return build


@pytest.fixture
def gen_row() -> Callable[..., str]:
    """01 한 행을 만드는 함수(`_gen_row`)."""
    return _gen_row


@pytest.fixture
def weather_row() -> Callable[..., str]:
    """02 한 행. `values`는 {열 이름: 값}, 주지 않은 열은 빈 값."""

    def build(day: str, values: dict[str, str] | None = None) -> str:
        values = values or {}
        unknown = set(values) - set(WEATHER_COLUMNS)
        assert not unknown, unknown
        return ",".join(["235", day, *(values.get(column, "") for column in WEATHER_COLUMNS)])

    return build


@pytest.fixture
def smp_row() -> Callable[..., str]:
    """03 한 행. `values`는 {열 이름: 값}, 주지 않은 열은 빈 값."""

    def build(day: str, values: dict[str, str] | None = None) -> str:
        values = values or {}
        unknown = set(values) - set(SMP_COLUMNS)
        assert not unknown, unknown
        return ",".join([day, *(values.get(column, "") for column in SMP_COLUMNS)])

    return build


@pytest.fixture
def replay_files(tmp_path) -> Callable[..., Path]:
    """리플레이 입력용 제공 폴더(00~04, 실제 파일과 같은 열). 행은 {열: 값}, 주지 않은 열은 빈 값."""
    from watt_data.replay.tables import GENERATION, INTEGRATED, SMP, WEATHER

    master = ("설비ID", "발전설비명_원본", "사업현황_사업명", "발전본부", "설치유형_추정", "기간시작", "기간종료")
    headers = {
        "00": master,
        "01": GENERATION.column_names,
        "02": WEATHER.column_names,
        "03": (*SMP.column_names, *(f"{h:02}시" for h in range(1, 25))),
        "04": INTEGRATED.column_names,
    }

    def build(facilities: Sequence[dict], generation=(), weather=(), smp=(), integrated=()) -> Path:
        rows = {"00": facilities, "01": generation, "02": weather, "03": smp, "04": integrated}
        for prefix, name in FILES.items():
            with (tmp_path / name).open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=headers[prefix], restval="")
                writer.writeheader()
                writer.writerows(rows[prefix])
        return tmp_path

    return build
