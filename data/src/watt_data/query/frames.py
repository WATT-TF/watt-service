"""제공 CSV 읽기. 파일마다 한 번만 읽고(실행 내 메모이제이션) 도구들이 같은 행을 나눠 쓴다.

열 이름은 제공 README_데이터사전의 이름을 그대로 쓴다. 파일 위치는 `watt_data.paths`가 정한다.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from functools import cached_property, lru_cache
from pathlib import Path

from ..paths import data_dir, provided_files
from .csv_io import read_csv
from .metrics import GENERATION, INTEGRATED, MASTER, SMP, WEATHER
from .selection import FacilityInfo

Row = dict[str, str]

# 00 설비마스터
COL_FACILITY_ID = "설비ID"
COL_NAME = "발전설비명_원본"
COL_PROJECT = "사업현황_사업명"
COL_HEADQUARTERS = "발전본부"
COL_INSTALL_TYPE = "설치유형_추정"
# 01~04 공통
COL_DATE = "일자"
# 01 발전량. `발전량_kWh`는 2025-01-01~06-30 단위 보정을 반영한 값, 원본은 `발전량_원본_kWh`(그 구간은 Wh로 추정)
COL_GENERATION = "발전량_kWh"
COL_RAW_GENERATION = "발전량_원본_kWh"
COL_UNIT_FLAG = "단위보정"
COL_CAPACITY = "설비용량_kW"  # 날짜별 등록 용량(2026-04-01부터 일부 설비 변경)


class Frames:
    """제공 00~04 행. 처음 쓸 때 읽고 이후에는 같은 목록을 돌려준다. 행을 고치지 않는다."""

    def __init__(self, files: Mapping[str, Path]) -> None:
        missing = [p for p in (MASTER, GENERATION, WEATHER, SMP, INTEGRATED) if p not in files]
        if missing:
            raise ValueError(f"제공 파일 접두어가 빠짐: {missing}")
        self._files = dict(files)

    def file_name(self, prefix: str) -> str:
        """근거(`evidence.source_file`)에 쓰는 파일 이름."""
        return self._files[prefix].name

    @cached_property
    def master(self) -> tuple[Row, ...]:
        return tuple(read_csv(self._files[MASTER]))

    @cached_property
    def generation(self) -> tuple[Row, ...]:
        return tuple(read_csv(self._files[GENERATION]))

    @cached_property
    def weather(self) -> tuple[Row, ...]:
        return tuple(read_csv(self._files[WEATHER]))

    @cached_property
    def smp(self) -> tuple[Row, ...]:
        return tuple(read_csv(self._files[SMP]))

    @cached_property
    def integrated(self) -> tuple[Row, ...]:
        return tuple(read_csv(self._files[INTEGRATED]))

    @cached_property
    def facilities(self) -> tuple[FacilityInfo, ...]:
        """00 마스터 순서 그대로. 사업명이 괄호 표기(미등재)면 이름으로 쓰지 않는다."""
        result = []
        for row in self.master:
            project = row.get(COL_PROJECT, "").strip()
            result.append(
                FacilityInfo(
                    facility_id=row[COL_FACILITY_ID].strip(),
                    name=row.get(COL_NAME, "").strip(),
                    project_name="" if project.startswith("(") else project,
                    headquarters=row.get(COL_HEADQUARTERS, "").strip(),
                    install_type=row.get(COL_INSTALL_TYPE, "").strip(),
                )
            )
        return tuple(result)

    @cached_property
    def facility_periods(self) -> dict[str, tuple[date, date]]:
        """설비별 01 행이 있는 첫날·마지막 날(데이터 기간). 행이 하나도 없는 설비는 빠진다.

        짧은 이력 판정은 이 데이터 기간으로 한다(설비 ID 끝자리로 판정하지 않는다).
        """
        spans: dict[str, tuple[date, date]] = {}
        for row in self.generation:
            facility_id, day = row.get(COL_FACILITY_ID, "").strip(), row.get(COL_DATE, "").strip()
            if not facility_id or not day:
                continue
            current = date.fromisoformat(day)
            first, last = spans.get(facility_id, (current, current))
            spans[facility_id] = (min(first, current), max(last, current))
        return spans


@lru_cache(maxsize=4)
def _load(directory: Path) -> Frames:
    return Frames(provided_files(directory))


def load_frames(directory: Path | None = None) -> Frames:
    """제공 데이터 폴더의 `Frames`. 같은 폴더는 한 번만 만든다(None = `WATT_DATA_DIR` 또는 기본 폴더).

    None이어도 먼저 실제 폴더로 바꾼 뒤 캐시하므로, 환경변수가 바뀌면 다른 폴더로 읽는다.
    """
    return _load((directory if directory is not None else data_dir()).resolve())
