"""도구 계획 system 프롬프트. 파일은 `<이름>_v<번호>.md`, 내용을 바꾸면 번호를 올린다.

LLM 도구 계획(서빙)과 파인튜닝 데이터 생성이 같은 함수(`plan_prompt`)를 쓴다. 학습 때와 서빙 때 문자열이 같아야 하므로
프롬프트 문자열을 다른 곳에 복사하지 않는다. 버전은 답의 `meta.prompt_version`과 학습 데이터 요약에 기록한다.
기본 판은 `plan_v2`다(P1-A03 결정 2026-11-01). `plan_v0`은 임시본, `plan_v3`은 폐기한 실험이다.
판 파일은 학습 데이터와 묶여 있으므로 내용을 고치지 않고 새 번호로 추가한다. 서빙 모델은 학습 때와 같은 판을 받아야 한다.

자리표시자: `{data_start}`·`{data_end}`(제공 기간), `{facility_table}`(설비 표, 00 설비마스터와 데이터 기간에서 만든다).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from importlib.resources import files

CURRENT_PLAN = "plan_v2"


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
