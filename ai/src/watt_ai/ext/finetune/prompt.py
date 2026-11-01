"""학습용 system 프롬프트: 서빙과 같은 `watt_ai.core.prompts.plan_prompt`를 그대로 쓴다(문자열 복사 금지).

계획 프롬프트 버전이 바뀌면(`CURRENT_PLAN`) 데이터를 다시 생성하기만 하면 된다. 버전은 summary.json에 남는다.
"""

from __future__ import annotations

from watt_ai.core.prompts import FacilityRow, RenderedPrompt, plan_prompt

from .vocab import Vocabulary


def system_prompt(vocab: Vocabulary, version: str | None = None) -> RenderedPrompt:
    rows = [
        FacilityRow(f.facility_id, f.name, f.project_name, f.headquarters, f.install_type, f.first_day, f.last_day)
        for f in vocab.facilities
    ]
    return plan_prompt(rows, vocab.supported) if version is None else plan_prompt(rows, vocab.supported, version)
