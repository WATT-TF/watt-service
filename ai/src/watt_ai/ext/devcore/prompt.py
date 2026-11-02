"""계획 system 프롬프트: core 의 `plan_prompt`를 그대로 부른다(문자열 복사 금지).

파인튜닝 모델은 학습 때와 **글자 하나까지 같은** system 프롬프트를 받아야 한다. 학습 데이터(`ext.finetune`)도
같은 함수로 만들므로, 설비 표만 같은 규칙(데이터 기간이 없는 설비는 뺌)으로 넘기면 된다.

판은 `EXT_PLAN_PROMPT_VERSION`(기본 plan_v2)으로 고른다. 모델을 바꾸면 그 모델의 학습 판으로 같이 바꾼다
(Mistral-Nemo LoRA·Qwen e4 = plan_v2, Qwen e2 = plan_v0). plan_v3 은 폐기한 실험이라 막는다. 판 파일이 없으면 오류로 멈춘다.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from datetime import date
from importlib.resources import files

from watt_ai.core import prompts as core_prompts
from watt_ai.core.prompts import FacilityRow, plan_prompt
from watt_data.query.frames import Frames
from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START

DEFAULT_VERSION = "plan_v2"
PROMPT_VERSION = DEFAULT_VERSION  # 지금 기본 판(리포트·계획 기록용 이름)
RETIRED = frozenset({"plan_v3"})  # 폐기한 실험 판(ai/finetune/RUNBOOK.md)
_VERSION = re.compile(r"^plan_v[0-9]+$")


def prompt_version(env: Mapping[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    version = env.get("EXT_PLAN_PROMPT_VERSION", "").strip() or DEFAULT_VERSION
    if version in RETIRED:
        raise ValueError(f"EXT_PLAN_PROMPT_VERSION={version}: 폐기한 실험 판이라 쓰지 않는다")
    if not _VERSION.match(version) or not files(core_prompts).joinpath(f"{version}.md").is_file():
        raise ValueError(f"EXT_PLAN_PROMPT_VERSION={version}: core/prompts 에 그 판이 없다")
    return version


def facility_rows(frames: Frames) -> list[FacilityRow]:
    periods = frames.facility_periods
    return [
        FacilityRow(
            info.facility_id,
            info.name,
            info.project_name,
            info.headquarters,
            info.install_type,
            *periods[info.facility_id],
        )
        for info in frames.facilities
        if info.facility_id in periods
    ]


def facility_table(frames: Frames) -> str:
    return core_prompts.facility_table(facility_rows(frames))


def system_prompt(
    frames: Frames,
    version: str = DEFAULT_VERSION,
    supported: tuple[date, date] = (SUPPORTED_START, SUPPORTED_END),
) -> str:
    return plan_prompt(facility_rows(frames), supported, version).text
