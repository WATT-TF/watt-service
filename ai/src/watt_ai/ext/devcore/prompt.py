"""계획 system 프롬프트. 설비 목록·데이터 기간은 제공 데이터(00 마스터·01 발전량)에서 채운다.

파인튜닝 모델은 학습 때와 **글자 하나까지 같은** system 프롬프트를 받아야 한다. 학습 데이터는 도구 계획 파인튜닝 PR(#29)의
`watt_ai.core.prompts.plan_prompt`로 만들었고(템플릿 `plan_v0.md`, e2 = `p3a01-20261029-8affd65`), 그 모듈은 아직 main 에 없다.
그래서 템플릿을 그대로 가져오고(`prompts/<판>.md`, 해시를 테스트로 고정) 렌더도 같은 규칙으로 한다:
설비 줄 `- 설비ID | 원본명 | 사업명(없으면 -) | 발전본부 | 설치유형 | 시작~끝`, 데이터 기간이 없는 설비는 뺌,
자리표시자는 문자열 치환, 끝 줄바꿈 제거. #29 가 main 에 들어오면 이 파일 대신 그 함수를 부른다.

판은 `EXT_PLAN_PROMPT_VERSION`(기본 plan_v0)으로 고른다. 모델을 바꾸면 그 모델의 학습 판으로 같이 바꾼다
(e2 = plan_v0, e4 = plan_v2). 판 파일이 없으면 오류로 멈춘다.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from datetime import date
from pathlib import Path

from watt_data.query.frames import Frames
from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START

DEFAULT_VERSION = "plan_v0"
PROMPT_VERSION = DEFAULT_VERSION  # 지금 기본 판(리포트·계획 기록용 이름)
_PROMPTS = Path(__file__).with_name("prompts")
_VERSION = re.compile(r"^plan_v[0-9]+$")


def prompt_version(env: Mapping[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    version = env.get("EXT_PLAN_PROMPT_VERSION", "").strip() or DEFAULT_VERSION
    if not _VERSION.match(version) or not (_PROMPTS / f"{version}.md").is_file():
        raise ValueError(f"EXT_PLAN_PROMPT_VERSION={version}: devcore/prompts 에 그 판이 없다")
    return version


def facility_table(frames: Frames) -> str:
    periods = frames.facility_periods
    lines = []
    for info in frames.facilities:
        if info.facility_id not in periods:
            continue
        first, last = periods[info.facility_id]
        lines.append(
            f"- {info.facility_id} | {info.name} | {info.project_name or '-'} | {info.headquarters} | "
            f"{info.install_type} | {first.isoformat()}~{last.isoformat()}"
        )
    return "\n".join(lines)


def system_prompt(
    frames: Frames,
    version: str = DEFAULT_VERSION,
    supported: tuple[date, date] = (SUPPORTED_START, SUPPORTED_END),
) -> str:
    template = (_PROMPTS / f"{version}.md").read_text(encoding="utf-8")
    values = {
        "{data_start}": supported[0].isoformat(),
        "{data_end}": supported[1].isoformat(),
        "{facility_table}": facility_table(frames),
    }
    text = template
    for placeholder, value in values.items():
        text = text.replace(placeholder, value)
    return text.rstrip("\n")
