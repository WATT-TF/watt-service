"""devcore 계획 프롬프트: 파인튜닝 학습 때와 글자 그대로 같아야 한다(Mistral-Nemo LoRA = plan_v2, Qwen e2 = plan_v0).

devcore 는 core `plan_prompt`를 그대로 부른다. 여기서는 학습 때 쓴 템플릿·도구 선언의 해시와, 설비 표를 학습과 같은 규칙으로
넘기는지를 고정한다. 해시는 ai 파트가 평가 때 기록한 값이다.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from importlib.resources import files

import pytest

from watt_ai.core import prompts as core_prompts
from watt_ai.core.prompts import FacilityRow, plan_prompt
from watt_ai.ext.devcore import prompt
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo

PLAN_V0_SHA256 = "3dd75c6d9d8fc4ee345defb7c707b689fe568c51514daae1d1a79c250a3a276f"  # Qwen e2
PLAN_V2_SHA256 = "50aa6ed279d71c90052518cb8daf572d3523b0a37d0abc55b60af3b2eff660a1"  # Mistral-Nemo LoRA·Qwen e4
TOOLS_SHA256 = "551c8ffeda9a5e211059cb3d3135ac5491639c11d682779a56ec251902578d25"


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
SUPPORTED = (date(2024, 1, 1), date(2024, 12, 31))


@pytest.mark.parametrize(("version", "sha256"), [("plan_v0", PLAN_V0_SHA256), ("plan_v2", PLAN_V2_SHA256)])
def test_template_is_the_training_one(version, sha256):
    data = files(core_prompts).joinpath(f"{version}.md").read_bytes()
    assert hashlib.sha256(data).hexdigest() == sha256


def test_tool_declarations_are_the_trained_ones():
    text = json.dumps(list(registry.declarations()), ensure_ascii=False, indent=2)
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == TOOLS_SHA256, (
        "도구 선언이 학습·평가 때와 다르다. 파인튜닝 모델의 도구 계획 정확도를 다시 재야 한다(ai 파트에 알림)"
    )


def test_facility_lines_follow_training_format_and_skip_facilities_without_data():
    assert prompt.facility_table(FRAMES).splitlines() == [
        "- XA-PV01 | 합성 1호 | 합성 사업 | 합성본부 | 지상형 | 2024-01-01~2024-12-31",
        "- XB-PV02 | 합성 2호 | - | 합성본부 | 건물형 | 2024-06-01~2024-12-31",
    ]


@pytest.mark.parametrize("version", ["plan_v0", "plan_v2"])
def test_render_is_core_plan_prompt(version):
    rows = [
        FacilityRow("XA-PV01", "합성 1호", "합성 사업", "합성본부", "지상형", date(2024, 1, 1), date(2024, 12, 31)),
        FacilityRow("XB-PV02", "합성 2호", "", "합성본부", "건물형", date(2024, 6, 1), date(2024, 12, 31)),
    ]
    text = prompt.system_prompt(FRAMES, version, supported=SUPPORTED)
    assert text == plan_prompt(rows, SUPPORTED, version).text
    assert "{" not in text and not text.endswith("\n")


def test_prompt_version_from_env():
    assert prompt.prompt_version({}) == "plan_v2"
    assert prompt.prompt_version({"EXT_PLAN_PROMPT_VERSION": " plan_v0 "}) == "plan_v0"
    for bad in ("plan_v3", "plan_v9", "../plan_v0", "x"):
        with pytest.raises(ValueError):
            prompt.prompt_version({"EXT_PLAN_PROMPT_VERSION": bad})
