"""core/prompts: 버전 파일 로딩, 자리표시자 채우기. 파인튜닝 데이터가 같은 문자열을 쓰는지."""

from datetime import date

from watt_ai.core.prompts import CURRENT_PLAN, FacilityRow, plan_prompt

ROWS = [
    FacilityRow(
        "AA-X01", "가람태양광#1", "가람 #1 태양광", "가람발전본부", "지상형", date(2023, 11, 1), date(2026, 8, 31)
    ),
    FacilityRow("AA-X05", "가람센터태양광", "", "가람발전본부", "건물형", date(2026, 4, 1), date(2026, 8, 31)),
]


def test_current_plan_prompt_fills_every_placeholder():
    rendered = plan_prompt(ROWS, (date(2023, 11, 1), date(2026, 8, 31)))
    assert rendered.version == CURRENT_PLAN
    assert "{" not in rendered.text and "}" not in rendered.text
    assert "2023-11-01~2026-08-31" in rendered.text
    assert "- AA-X05 | 가람센터태양광 | - | 가람발전본부 | 건물형 | 2026-04-01~2026-08-31" in rendered.text


def test_finetune_system_prompt_is_the_serving_prompt():
    from watt_ai.ext.finetune.prompt import system_prompt
    from watt_ai.ext.finetune.vocab import build_vocabulary
    from watt_data.query.selection import FacilityInfo

    infos = [FacilityInfo(r.facility_id, r.name, r.project_name, r.headquarters, r.install_type) for r in ROWS]
    vocab = build_vocabulary(infos, {r.facility_id: (r.first_day, r.last_day) for r in ROWS}, [])
    assert system_prompt(vocab) == plan_prompt(ROWS, vocab.supported)
