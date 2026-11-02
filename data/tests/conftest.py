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


# ---------- 운영보고서(watt_data.report) 합성 제공 폴더 ----------
# 실제 설비 ID(구조 정보)를 쓰지만 발전량·SMP·기상 값은 모두 지어낸 값이다(공개 질문 값과 무관).
REPORT_WEEK = ("2024-05-06", "2024-05-12")  # 대상 주(월~일). 전주는 2024-04-29~05-05


def _report_rows():
    from datetime import date, timedelta
    from decimal import ROUND_HALF_EVEN, Decimal

    def days(a: str, b: str):
        d0, d1 = date.fromisoformat(a), date.fromisoformat(b)
        return [(d0 + timedelta(i)).isoformat() for i in range((d1 - d0).days + 1)]

    facilities = [
        {"설비ID": "BR-PV01", "발전설비명_원본": "가1", "사업현황_사업명": "가 #1 태양광", "발전본부": "보령발전본부"},
        {
            "설비ID": "BR-PV06",
            "발전설비명_원본": "가6원본",
            "사업현황_사업명": "(사업현황 미등재)",
            "발전본부": "보령발전본부",
        },
        {
            "설비ID": "BR-PV07",
            "발전설비명_원본": "가7",
            "사업현황_사업명": "(사업현황 미등재)",
            "발전본부": "보령발전본부",
        },
        {"설비ID": "SB-PV01", "발전설비명_원본": "나1", "사업현황_사업명": "나 태양광", "발전본부": "신보령발전본부"},
    ]
    span = days("2024-04-22", "2024-05-19")
    smp = {d: Decimal("100") + i for i, d in enumerate(span)}
    gen = []

    def add(fid: str, day: str, kwh: str, cap: str) -> None:
        util = (Decimal(kwh) / Decimal(cap) / 24).quantize(Decimal("0.0001"))
        gen.append(
            {
                "설비ID": fid,
                "일자": day,
                "설비용량_kW": cap,
                "발전량_kWh": kwh,
                "이용률": str(util),
                "단위보정": "N",
                "발전량_원본_kWh": kwh,
                "발전량_이상플래그": "0또는결측" if Decimal(kwh) == 0 else "",
            }
        )

    for i, d in enumerate(span):
        cap = "100" if d < "2024-05-10" else "110" if d < "2024-05-14" else "120"  # 기간 안 변경 1번, 종료일 뒤 1번
        add("BR-PV01", d, f"{200 + i}.5", cap)
        if d == "2024-05-08":
            continue  # SB-PV01 행 누락
        add("SB-PV01", d, "0" if d == "2024-05-09" else f"{400 + 2 * i}.25", "200")
    for d in days("2024-05-08", "2024-05-19"):  # 주 중간에 첫 기록
        add("BR-PV06", d, "30.125", "50")
    for d in days("2024-05-13", "2024-05-19"):  # 종료일 뒤에만 기록(대상이 아니어야 함)
        add("BR-PV07", d, "99999", "500")
    weather = [
        {
            "ASOS지점": "235",
            "일자": d,
            "일사합_MJm2": "" if d == "2024-05-07" else "15.5",
            "일사관측시간수": "6" if d == "2024-05-07" else "13",
            "강수량_mm": "1.5",
        }
        for d in span
    ]
    smp_rows = [{"일자": d, "SMP지역": "육지", "SMP_주간평균_07to18": str(v)} for d, v in smp.items()]
    integrated = []
    for g in gen:
        product = Decimal(g["발전량_kWh"]) * smp[g["일자"]]
        integrated.append(
            {
                **g,
                "SMP_주간평균_07to18": str(smp[g["일자"]]),
                "추정정산액_원": str(product.quantize(Decimal(1), ROUND_HALF_EVEN)),
            }
        )
    return facilities, gen, weather, smp_rows, integrated


@pytest.fixture
def report_dir(replay_files) -> Path:
    """보고서 합성 제공 폴더: 설비 4기(BR-PV06은 주 중간 첫 기록, BR-PV07은 종료일 뒤에만), 행 누락·0 기록·용량 변경 포함."""
    facilities, gen, weather, smp, integrated = _report_rows()
    return replay_files(facilities, generation=gen, weather=weather, smp=smp, integrated=integrated)


# ---------- 운영보고서 월간 합성 제공 폴더(2023-11-01~2025-06-30, 값은 모두 지어낸 값) ----------
def _monthly_rows():
    from datetime import date, timedelta
    from decimal import ROUND_HALF_EVEN, Decimal

    start, end = date(2023, 11, 1), date(2025, 6, 30)
    span = [start + timedelta(i) for i in range((end - start).days + 1)]
    facilities = [
        {"설비ID": "BR-PV01", "발전설비명_원본": "가1", "사업현황_사업명": "가 #1 태양광", "발전본부": "보령발전본부"},
        {
            "설비ID": "BR-PV06",
            "발전설비명_원본": "가6원본",
            "사업현황_사업명": "(사업현황 미등재)",
            "발전본부": "보령발전본부",
        },
        {"설비ID": "SB-PV01", "발전설비명_원본": "나1", "사업현황_사업명": "나 태양광", "발전본부": "신보령발전본부"},
    ]
    smp = {d: Decimal(100) + Decimal(d.toordinal() % 7) * Decimal("1.5") for d in span}
    gen = []

    def add(fid, d, kwh, cap):
        util = (kwh / Decimal(cap) / 24).quantize(Decimal("0.0001"))
        gen.append(
            {
                "설비ID": fid,
                "일자": d.isoformat(),
                "설비용량_kW": cap,
                "발전량_kWh": str(kwh),
                "이용률": str(util),
                "단위보정": "N",
                "발전량_원본_kWh": str(kwh),
                "발전량_이상플래그": "0또는결측" if kwh == 0 else "",
            }
        )

    for d in span:
        add("BR-PV01", d, Decimal(100) + d.day + Decimal(d.month) / 2, "100" if d < date(2025, 4, 1) else "110")
        if d == date(2025, 3, 10):
            continue  # SB-PV01 행 누락
        add("SB-PV01", d, Decimal(0) if d == date(2025, 3, 11) else Decimal(200) + d.day * Decimal("2.25"), "300")
        if d >= date(2025, 3, 15):
            add("BR-PV06", d, Decimal("10.125"), "40")  # 2025-03 중간에 첫 기록
    weather = [
        {
            "ASOS지점": "235",
            "일자": d.isoformat(),
            "일사합_MJm2": "12.5",
            "일사관측시간수": "12",
            "강수량_mm": "0",
            "평균전운량": "1.0" if d >= date(2024, 3, 1) else "",  # 전운량은 2024-03부터(효율 저하일 판정 시작 시험)
        }
        for d in span
    ]
    smp_rows = [{"일자": d.isoformat(), "SMP지역": "육지", "SMP_주간평균_07to18": str(v)} for d, v in smp.items()]
    integrated = [
        {
            **g,
            "SMP_주간평균_07to18": str(smp[date.fromisoformat(g["일자"])]),
            "추정정산액_원": str(
                (Decimal(g["발전량_kWh"]) * smp[date.fromisoformat(g["일자"])]).quantize(Decimal(1), ROUND_HALF_EVEN)
            ),
        }
        for g in gen
    ]
    return facilities, gen, weather, smp_rows, integrated


@pytest.fixture
def report_month_dir(replay_files) -> Path:
    """월간 합성 폴더: 설비 3기(BR-PV06은 2025-03-15 첫 기록), SB-PV01 2025-03-10 행 누락·03-11 0 기록, BR-PV01 2025-04 용량 변경."""
    facilities, gen, weather, smp, integrated = _monthly_rows()
    return replay_files(facilities, generation=gen, weather=weather, smp=smp, integrated=integrated)
