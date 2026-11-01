"""LLM 계획기 통합 — 실제 OpenAI 호환 서버(`LLM_BASE_URL`·`LLM_MODEL`)가 있을 때만 돈다. 없으면 건너뛴다(CI).

질문은 합성 설비표(가람·나래)에 맞춘 합성 패러프레이즈다. 모델 출력은 흔들리므로 정확한 인자 대신 계획의 꼴만 본다:
구현된 도구만 부르는지, 질문의 설비가 호출에 들어가는지, 비교 질문이면 두 설비를 모두 덮는지.
"""

from __future__ import annotations

from datetime import date

import pytest

from watt_ai.core.config import llm_settings
from watt_ai.core.llm import OpenAIChatClient
from watt_ai.core.planning.llm import LLMPlanner
from watt_ai.core.planning.tool_defs import implemented_tool_names, tool_definitions
from watt_ai.core.prompts import CURRENT_PLAN, FacilityRow, plan_prompt

SETTINGS = llm_settings()
pytestmark = pytest.mark.skipif(not SETTINGS.enabled, reason="LLM_BASE_URL·LLM_MODEL이 없어 LLM 통합 테스트를 건너뛴다")

ROWS = [
    FacilityRow(
        "XA-PV01", "가람태양광#1", "가람 #1 태양광", "보령발전본부", "지상형", date(2023, 11, 1), date(2026, 8, 31)
    ),
    FacilityRow(
        "XB-PV01", "나래태양광", "나래 태양광", "신보령발전본부", "지상형", date(2023, 11, 1), date(2026, 8, 31)
    ),
]
PROMPT_VERSION = CURRENT_PLAN  # 채점 경로 기본 판


@pytest.fixture(scope="module")
def planner():
    prompt = plan_prompt(ROWS, (date(2023, 11, 1), date(2026, 8, 31)), PROMPT_VERSION)
    return LLMPlanner(OpenAIChatClient(SETTINGS, role="tool"), prompt, tool_definitions())


def _facilities(plan) -> set[str]:
    return {f for c in plan.calls for f in (c.args.get("facility_ids") or [])}


def test_single_facility_question_plans_implemented_tools(planner):
    plan = planner.plan("가람 1호 태양광이 2024년 3월 한 달 동안 만든 전력량 합계를 알려줘")
    assert plan.source == "llm" and plan.prompt_version == PROMPT_VERSION
    assert plan.calls and {c.tool for c in plan.calls} <= set(implemented_tool_names())
    assert "XA-PV01" in _facilities(plan)


def test_comparison_question_covers_both_facilities(planner):
    plan = planner.plan("2024년 3월 기준으로 가람 1호와 나래 태양광의 발전량을 비교해 줘")
    assert {"XA-PV01", "XB-PV01"} <= _facilities(plan)
