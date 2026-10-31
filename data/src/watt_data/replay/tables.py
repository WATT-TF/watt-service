"""리플레이 자료 표 정의 — 제공 파일의 날짜별 행을 그대로 담는 표 5개.

열 이름·형식·키는 적재 ETL의 `data/db/mapping.json`에서 읽는다(일반 모드 적재 표 `provided.<같은 이름>`과 같다).
그래서 백엔드는 일반 모드 조회를 리플레이 뷰 `replay.v_<표>`에 그대로 쓸 수 있다(`load_id` 대신 `generation`).
`smp_hourly`는 03의 01~24시 열을 정산시간(1~24) 행으로 푼 것이다(ETL 안의 정의와 같음, 시간대 이동 없음).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ..paths import REPO_ROOT

DAY_COLUMN = "일자"
MAPPING = REPO_ROOT / "data" / "db" / "mapping.json"


@dataclass(frozen=True)
class DataTable:
    name: str
    prefix: str  # 제공 파일 접두어 00~04
    keys: tuple[str, ...]
    columns: tuple[tuple[str, str], ...]  # (열, SQL 형식) 순서 = INSERT 순서

    @property
    def column_names(self) -> tuple[str, ...]:
        return tuple(name for name, _ in self.columns)


_SPECS = {spec["table"]: spec for spec in json.loads(MAPPING.read_text(encoding="utf-8"))}


def _provided(name: str) -> DataTable:
    spec = _SPECS[f"provided.{name}"]
    return DataTable(name, spec["file"][:2], tuple(spec["keys"]), tuple(spec["columns"].items()))


GENERATION = _provided("generation_daily")
WEATHER = _provided("weather_daily")
SMP = _provided("smp_daily")
SMP_HOURLY = DataTable(
    "smp_hourly",
    "03",
    ("SMP지역", "일자", "정산시간"),
    (("SMP지역", "text"), ("일자", "date"), ("정산시간", "integer"), ("SMP", "numeric")),
)
INTEGRATED = _provided("integrated_daily")
TABLES = (GENERATION, WEATHER, SMP, SMP_HOURLY, INTEGRATED)
HOURS = tuple(range(1, 25))


def convert(value: str | None, kind: str) -> str | date | int | Decimal | None:
    """CSV 문자열 → 자료형. 빈 문자열·공백은 None(ETL `convert`와 같은 규칙, 날짜는 date로 돌려준다)."""
    if value is None:
        raise ValueError("CSV 열 개수 부족")
    if value.strip() == "":
        return None
    if "\x00" in value:
        raise ValueError("NUL 문자는 허용하지 않음")
    if kind == "text":
        return value
    text = value.strip()
    if kind == "date":
        return date.fromisoformat(text)
    if kind == "integer":
        if not re.fullmatch(r"[+-]?\d+", text):
            raise ValueError("정수가 아님: " + text)
        return int(text)
    number = Decimal(text)
    if not number.is_finite():
        raise ValueError("유한 숫자가 아님: " + text)
    return number


def row_values(table: DataTable, record: dict[str, str]) -> tuple:
    """CSV 한 행(dict) → 표 열 순서의 값 튜플."""
    return tuple(convert(record.get(name), kind) for name, kind in table.columns)


def hourly_values(record: dict[str, str]) -> list[tuple]:
    """03 한 행 → smp_hourly 24행(정산시간 1~24, 값은 `01시`~`24시` 열)."""
    kinds = dict(SMP_HOURLY.columns)
    return [
        (
            convert(record.get("SMP지역"), kinds["SMP지역"]),
            convert(record.get(DAY_COLUMN), kinds[DAY_COLUMN]),
            hour,
            convert(record.get(f"{hour:02}시"), kinds["SMP"]),
        )
        for hour in HOURS
    ]
