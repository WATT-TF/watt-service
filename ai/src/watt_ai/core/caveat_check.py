"""caveat 검사(DEC-20261028-04 1·3절·보완 3·4): 답의 `data_caveats`가 status·figures와 모순되지 않는지 본다.

caveat 적용 조건(짧은 이력은 데이터 기간, 기간 기준·값 제시 기준 등)은 판정기(`watt_data.query.judgement`)가 정한다.
검증기는 그 조건을 다시 추측하지 않고 다음만 확인한다.

- 06 enum 안의 코드이고 중복이 없다.
- 판정기 caveat(`expected`)가 주어지면 답의 caveat와 같다.
- refused는 figures가 비어 있다. 증거는 0행 조회여도 된다. 수치 없는 거절에는 값 제시 기준 코드를 넣지 않는다(보완 3).
- `OUT_OF_SCOPE`는 답하지 못한 부분이 있다는 뜻이라 answered에 붙지 않는다.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

from watt_contracts import CAVEAT_CODES

# 값을 낸 호출에만 붙는 코드. `ZERO_OR_MISSING_DAYS`는 값이 없어도 붙는 예외라 여기에 없다(보완 3·4)
VALUE_PRESENTED_ONLY = frozenset({"UNIT_CORRECTED_2025H1", "ESTIMATED_SETTLEMENT", "CAPACITY_FACTOR_SIMPLE"})


def caveat_errors(answer: Mapping[str, Any], expected: Collection[str] | None = None) -> list[str]:
    """위반 사유 목록(비어 있으면 통과). 사유는 `rule_errors`에 그대로 남는다."""
    caveats, status = answer.get("data_caveats"), answer.get("status")
    if not isinstance(caveats, list):
        return ["caveats_not_list"]
    errors = []
    if len(caveats) != len(set(caveats)):
        errors.append("caveats_duplicate")
    errors += [f"caveat_unknown:{c}" for c in caveats if c not in CAVEAT_CODES]
    if status == "refused" and answer.get("figures"):
        errors.append("refused_with_figures")
    if status == "refused":
        errors += [f"caveat_without_value:{c}" for c in caveats if c in VALUE_PRESENTED_ONLY]
    if status == "answered" and "OUT_OF_SCOPE" in caveats:
        errors.append("out_of_scope_on_answered")
    if expected is not None and set(caveats) != set(expected):
        errors.append(f"caveats_differ_from_judgement:{sorted(set(caveats) ^ set(expected))}")
    return errors
