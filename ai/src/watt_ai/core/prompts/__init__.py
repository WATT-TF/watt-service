"""도구 계획 system 프롬프트. 파일은 `<이름>_v<번호>.md`, 내용을 바꾸면 번호를 올린다.

LLM 도구 계획(서빙)과 파인튜닝 데이터 생성이 같은 함수(`plan_prompt`)를 쓴다. 학습 때와 서빙 때 문자열이 같아야 하므로
프롬프트 문자열을 다른 곳에 복사하지 않는다. 버전은 답의 `meta.prompt_version`과 학습 데이터 요약에 기록한다.
`plan_v0`은 임시본이다. 정식 계획 프롬프트(`plan_v1.md`)를 추가하면 `CURRENT_PLAN`을 바꾼다.

자리표시자: `{data_start}`·`{data_end}`(제공 기간), `{facility_table}`(설비 표, 00 설비마스터와 데이터 기간에서 만든다).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from importlib.resources import files

CURRENT_PLAN = "plan_v0"


@dataclass(frozen=True)
class FacilityRow:
    facility_id: str
    name: str
    project_name: str
    headquarters: str
    install_type: str
    first_day: date
    last_day: date


@dataclass(frozen=True)
class RenderedPrompt:
    version: str
    text: str


def facility_table(rows: Sequence[FacilityRow]) -> str:
    return "\n".join(
        f"- {r.facility_id} | {r.name} | {r.project_name or '-'} | {r.headquarters} | {r.install_type} | "
        f"{r.first_day.isoformat()}~{r.last_day.isoformat()}"
        for r in rows
    )


def plan_prompt(
    rows: Sequence[FacilityRow], supported: tuple[date, date], version: str = CURRENT_PLAN
) -> RenderedPrompt:
    template = files(__package__).joinpath(f"{version}.md").read_text(encoding="utf-8")
    values = {
        "{data_start}": supported[0].isoformat(),
        "{data_end}": supported[1].isoformat(),
        "{facility_table}": facility_table(rows),
    }
    text = template
    for placeholder, value in values.items():
        text = text.replace(placeholder, value)
    return RenderedPrompt(version, text.rstrip("\n"))
