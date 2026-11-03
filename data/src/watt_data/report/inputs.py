"""보고서 입력 — 제공 00~04를 읽고 **보고서 종료일까지만** 남긴다.

- 본문을 만드는 함수는 `cut(end)`로 자른 `ReportData`만 받는다. 종료일 뒤 행은 처음부터 보지 못한다(미래 자료 차단).
- 00 설비마스터에서는 ID·이름·본부만 쓴다. 00의 기간·용량 변경이력·평균이용률은 뒷날 정보라 쓰지 않는다
  (첫 기록일·용량은 01 행에서 직접 구한다, v2 2-6).
- 값은 `Decimal`로 읽는다(문자열 그대로, 부동소수 오차 없음). 빈 칸은 None이고 0으로 채우지 않는다.
- 중복 행은 여기서 고르지 않고 그대로 둔다. 입력 검사(checks 단계)가 찾아서 생성을 멈춘다.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

from .. import paths

GENERATION_FILE, WEATHER_FILE, SMP_FILE, INTEGRATED_FILE = "01", "02", "03", "04"
HQ_SUFFIX = "발전본부"


@dataclass(frozen=True)
class FacilityMeta:
    """00 마스터의 이름·본부(보고서 표시용). 사업현황 미등재(괄호 표기)면 원본 설비명을 쓴다."""

    facility_id: str
    name: str
    hq: str  # 보령 | 신보령


@dataclass(frozen=True)
class GenRecord:
    """01 한 행. `utilization`은 01 `이용률` 열(비율 0~1) 그대로다."""

    facility_id: str
    day: date
    kwh: Decimal | None
    capacity_kw: Decimal | None
    utilization: Decimal | None
    unit_corrected: bool
    kwh_text: str = ""  # 원문. 빈 칸(0으로 합산, README 66행)과 숫자가 아닌 값(입력 검사 실패)을 나누려고 둔다


@dataclass(frozen=True)
class WeatherRecord:
    """02 한 행. 일사는 결측이면 None(0으로 채우지 않음, README 35행), 강수는 결측=0으로 집계된 값."""

    day: date
    irradiance: Decimal | None
    irradiance_hours: int
    precipitation: Decimal | None
    cloud: Decimal | None = None  # 평균전운량(효율 저하일 판정의 맑은 날 조건)


@dataclass(frozen=True)
class SmpRecord:
    day: date
    daytime_mean: Decimal | None  # SMP_주간평균_07to18(06:00~18:00, README 37행)
    daytime_mean_text: str  # 04와 문자열로 대조하려고 원문을 둔다


@dataclass(frozen=True)
class IntegratedRecord:
    """04 한 행에서 추정정산액 대조에 쓰는 칸(원문 문자열)."""

    facility_id: str
    day: date
    kwh_text: str
    smp_text: str
    settlement_text: str


@dataclass(frozen=True)
class ReportData:
    facilities: tuple[FacilityMeta, ...]  # 00 순서
    generation: tuple[GenRecord, ...]
    weather: tuple[WeatherRecord, ...]
    smp: tuple[SmpRecord, ...]
    integrated: tuple[IntegratedRecord, ...]
    file_names: dict[str, str]  # 접두어 → 파일 이름
    file_sha256: dict[str, str]  # 파일 이름 → SHA-256(파일 전체)
    until: date | None = None  # None = 자르지 않음

    def cut(self, end: date) -> ReportData:
        """`end`(포함)까지의 행만 남긴 사본. 이미 더 이른 날로 잘렸으면 그 날을 넘지 않는다."""
        if self.until is not None and self.until < end:
            end = self.until
        return replace(
            self,
            generation=tuple(r for r in self.generation if r.day <= end),
            weather=tuple(r for r in self.weather if r.day <= end),
            smp=tuple(r for r in self.smp if r.day <= end),
            integrated=tuple(r for r in self.integrated if r.day <= end),
            until=end,
        )

    def meta(self, facility_id: str) -> FacilityMeta:
        for facility in self.facilities:
            if facility.facility_id == facility_id:
                return facility
        raise KeyError(facility_id)


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _dec(raw: str | None) -> Decimal | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def _day(raw: str) -> date:
    return date.fromisoformat(raw.strip())


def _facility(row: dict[str, str]) -> FacilityMeta:
    project = row.get("사업현황_사업명", "").strip()
    name = row.get("발전설비명_원본", "").strip() if not project or project.startswith("(") else project
    hq = row.get("발전본부", "").strip()
    return FacilityMeta(row["설비ID"].strip(), name, hq.removesuffix(HQ_SUFFIX))


def _gen(row: dict[str, str]) -> GenRecord:
    return GenRecord(
        facility_id=row["설비ID"].strip(),
        day=_day(row["일자"]),
        kwh=_dec(row.get("발전량_kWh")),
        capacity_kw=_dec(row.get("설비용량_kW")),
        utilization=_dec(row.get("이용률")),
        unit_corrected=row.get("단위보정", "").strip().startswith("Y"),
        kwh_text=row.get("발전량_kWh", "").strip(),
    )


def _weather(row: dict[str, str]) -> WeatherRecord:
    hours = _dec(row.get("일사관측시간수"))
    return WeatherRecord(
        day=_day(row["일자"]),
        irradiance=_dec(row.get("일사합_MJm2")),
        irradiance_hours=int(hours) if hours is not None else 0,
        precipitation=_dec(row.get("강수량_mm")),
        cloud=_dec(row.get("평균전운량")),
    )


def _smp(row: dict[str, str]) -> SmpRecord:
    text = row.get("SMP_주간평균_07to18", "").strip()
    return SmpRecord(day=_day(row["일자"]), daytime_mean=_dec(text), daytime_mean_text=text)


def _integrated(row: dict[str, str]) -> IntegratedRecord:
    return IntegratedRecord(
        facility_id=row["설비ID"].strip(),
        day=_day(row["일자"]),
        kwh_text=row.get("발전량_kWh", "").strip(),
        smp_text=row.get("SMP_주간평균_07to18", "").strip(),
        settlement_text=row.get("추정정산액_원", "").strip(),
    )


@lru_cache(maxsize=2)
def _load(directory: Path, stamp: tuple) -> ReportData:  # stamp: 파일이 바뀌면 다시 읽게 하는 캐시 키
    files = paths.provided_files(directory)
    return ReportData(
        facilities=tuple(_facility(r) for r in _read(files["00"])),
        generation=tuple(_gen(r) for r in _read(files[GENERATION_FILE])),
        weather=tuple(_weather(r) for r in _read(files[WEATHER_FILE])),
        smp=tuple(_smp(r) for r in _read(files[SMP_FILE])),
        integrated=tuple(_integrated(r) for r in _read(files[INTEGRATED_FILE])),
        file_names={prefix: path.name for prefix, path in files.items()},
        file_sha256={path.name: paths.sha256(path) for path in files.values()},
    )


def load_report_data(directory: Path | None = None) -> ReportData:
    """제공 폴더(None = `watt_data.paths` 규칙)의 00~04 전체. 쓰기 전에 반드시 `cut(종료일)`한다.

    같은 폴더는 한 번만 읽는다. 파일 크기·수정 시각이 바뀌면 다시 읽는다.
    """
    root = (directory if directory is not None else paths.data_dir()).resolve()
    stamp = tuple(
        (path.name, path.stat().st_size, path.stat().st_mtime_ns) for path in paths.provided_files(root).values()
    )
    return _load(root, stamp)
