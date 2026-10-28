"""data 테스트 공용: 합성 제공 CSV로 `Frames`를 만든다(실제 공개 질문·값 없음)."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import pytest

from watt_data.query.frames import Frames

MASTER_HEADER = "설비ID,발전설비명_원본,사업현황_사업명,발전본부,설치유형_추정"
SMP_HEADER = "일자,SMP_주간평균_07to18"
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
    def build(generation_rows: Sequence[str], smp_rows: Sequence[str] = ()) -> Frames:
        """`smp_rows`: 03 행 `일자,SMP_주간평균_07to18`(예: "2024-01-01,120.5", 값이 빈 행은 "2024-01-01,")."""
        texts = {
            "00": "\n".join((MASTER_HEADER, *MASTER_ROWS)),
            "01": "\n".join((GEN_HEADER, *generation_rows)),
            "02": "ASOS지점,일자",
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
