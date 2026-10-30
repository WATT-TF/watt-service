"""답 조립 테스트용 합성 도구 결과·합성 제공 CSV. 공개 질문·정답값을 쓰지 않는다(값은 임의 합성)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from watt_ai.core.execution import ExecutedCall
from watt_ai.core.planning import PlannedCall
from watt_data.query.common import Evidence, Excluded, Members, ToolResult, Usage, ValueRow
from watt_data.query.frames import Frames
from watt_data.query.judgement import Judgement
from watt_data.query.records import DayCount

GEN_FILE = "01_보령태양광_발전량_일별.csv"
SMP_FILE = "03_SMP_육지_일별집계_시간별포함.csv"
WEATHER_FILE = "02_보령ASOS_일별집계.csv"
JAN_2025 = (date(2025, 1, 1), date(2025, 1, 31))


@dataclass(frozen=True)
class RefRow(ValueRow):
    """data v0.5에서 값 행에 붙는 도구 안 근거 인덱스(`evidence`)를 흉내 낸다."""

    evidence: int = 0


def evidence(file_name: str = GEN_FILE, text: str = "설비ID in [BR-PV01] and 2025-01-01<=일자<=2025-01-31") -> Evidence:
    return Evidence(file_name, text, ("일자",), 3)


def usage(
    used: Sequence[str] | None = ("BR-PV01",),
    start: date | None = date(2025, 1, 1),
    end: date | None = date(2025, 1, 31),
    day_counts: tuple[DayCount, ...] = (),
) -> Usage:
    return Usage(tuple(used or ()), start, end, ("발전량",), used_facilities=tuple(used or ()), day_counts=day_counts)


def result(
    values: Sequence[ValueRow],
    evidences: Sequence[Evidence] = (),
    used: Sequence[str] | None = ("BR-PV01",),
    *,
    facility_tool: bool = True,
    day_counts: tuple[DayCount, ...] = (),
    diagnostics: Sequence[ValueRow] = (),
    tool: str = "get_generation",
    period: tuple[date, date] = JAN_2025,
    excluded: Sequence[str] = (),
) -> ToolResult:
    """`period` = 계산 기간(`usage.start~end`). 파생 수치는 이 기간과 `frames`의 데이터 기간을 비교한다.

    `excluded` = 요청했지만 그 기간에 데이터가 없어 뺀 설비(`members.excluded`, 사유 no_data_in_period).
    """
    gone = tuple(Excluded(f, "no_data_in_period") for f in excluded)
    members = Members(tuple(used or ()), gone) if facility_tool else None
    return ToolResult(
        tool,
        tuple(values),
        tuple(evidences) or (evidence(),),
        usage(used, *period, day_counts=day_counts),
        "full",
        members,
        diagnostics=tuple(diagnostics),
    )


def total(value: float, unit: str = "kWh", label: str = "기간 합계", period: tuple[date, date] = JAN_2025) -> ValueRow:
    return ValueRow(label, value, unit, "sum(x)", None, *period)


def executed(tool: str, args: dict, res: ToolResult) -> ExecutedCall:
    return ExecutedCall(PlannedCall(tool, args), res)


def judgement(status: str = "answered", caveats: tuple[str, ...] = ()) -> Judgement:
    return Judgement(status, caveats, (), 0)  # type: ignore[arg-type]


# --- 합성 제공 CSV (pipeline 테스트: 판정기가 설비 데이터 기간을 읽는다) ---
MASTER = "설비ID,발전설비명_원본,사업현황_사업명,발전본부,설치유형_추정\nBR-PV01,가나태양광,가나 태양광,보령발전본부,지상형\n"
GEN_HEADER = "설비ID,발전설비명_원본,발전본부,설치유형_추정,일자,설비용량_kW,발전량_kWh,이용률,단위보정,발전량_원본_kWh,발전량_이상플래그"
SMP_HEADER = "일자,SMP_주간평균_07to18,SMP_일가중평균_KPX,SMP_단순평균,SMP_최대,SMP_최소"


def synthetic_frames(
    root: Path, days: Sequence[str], kwh: float = 10.0, more: Mapping[str, Sequence[str]] | None = None
) -> Frames:
    """BR-PV01의 `days` 행. `more` = {설비 ID: 날짜들}로 다른 설비 행을 더한다(설비 데이터 기간이 다른 경우)."""
    extra = dict(more or {})
    rows = [
        f"{facility_id},가나태양광,보령발전본부,지상형,{d},100,{kwh},0.1,N,{kwh},"
        for facility_id, facility_days in {"BR-PV01": days, **extra}.items()
        for d in facility_days
    ]
    master = MASTER + "".join(f"{f},가나태양광,가나 태양광,보령발전본부,지상형\n" for f in extra)
    texts = {
        "00_설비마스터.csv": master,
        GEN_FILE: "\n".join((GEN_HEADER, *rows)) + "\n",
        WEATHER_FILE: "ASOS지점,일자\n",
        SMP_FILE: SMP_HEADER + "\n",
        "04_통합_설비일별_발전x기상xSMP.csv": "설비ID,일자\n",
    }
    paths = {}
    for name, text in texts.items():
        path = root / name
        path.write_text("﻿" + text, encoding="utf-8")
        paths[name[:2]] = path
    return Frames(paths)
