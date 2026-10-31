"""devcore 계획 프롬프트: 파인튜닝 학습 때와 글자 그대로 같아야 한다(파인튜닝 e2 = plan_v0, 학습 렌더 63d4968).

학습 렌더러 자체는 main 에 없어(#29) 여기서는 템플릿 해시와 렌더 규칙을 고정한다.
11/01 학습 렌더러와 제공 파일로 바이트 비교해 같음을 확인했다(858자).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pytest

from watt_ai.ext.devcore import prompt
from watt_data.query.selection import FacilityInfo

# 파인튜닝 브랜치들(63d4968·tool-plan-lora·model-profiles)의 core/prompts/plan_v0.md 와 같은 해시
PLAN_V0_SHA256 = "3dd75c6d9d8fc4ee345defb7c707b689fe568c51514daae1d1a79c250a3a276f"


@dataclass
class Frames:
    facilities: tuple[FacilityInfo, ...]
    facility_periods: dict[str, tuple[date, date]] = field(default_factory=dict)


FRAMES = Frames(
    (
        FacilityInfo("XA-PV01", "합성 1호", "합성 사업", "합성본부", "지상형"),
        FacilityInfo("XB-PV02", "합성 2호", "", "합성본부", "건물형"),
        FacilityInfo("XC-PV03", "기간 없음", "", "합성본부", "수상형"),
    ),
    {"XA-PV01": (date(2024, 1, 1), date(2024, 12, 31)), "XB-PV02": (date(2024, 6, 1), date(2024, 12, 31))},
)


def test_template_is_the_training_one():
    path = Path(prompt.__file__).with_name("prompts") / "plan_v0.md"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == PLAN_V0_SHA256


def test_facility_lines_follow_training_format_and_skip_facilities_without_data():
    assert prompt.facility_table(FRAMES).splitlines() == [
        "- XA-PV01 | 합성 1호 | 합성 사업 | 합성본부 | 지상형 | 2024-01-01~2024-12-31",
        "- XB-PV02 | 합성 2호 | - | 합성본부 | 건물형 | 2024-06-01~2024-12-31",
    ]


def test_render_fills_placeholders_and_trims_end():
    text = prompt.system_prompt(FRAMES, supported=(date(2024, 1, 1), date(2024, 12, 31)))
    assert "2024-01-01~2024-12-31" in text and prompt.facility_table(FRAMES) in text
    assert "{" not in text and not text.endswith("\n")


def test_prompt_version_from_env():
    assert prompt.prompt_version({}) == "plan_v0"
    assert prompt.prompt_version({"EXT_PLAN_PROMPT_VERSION": " plan_v0 "}) == "plan_v0"
    for bad in ("plan_v9", "../plan_v0", "x"):
        with pytest.raises(ValueError):
            prompt.prompt_version({"EXT_PLAN_PROMPT_VERSION": bad})
