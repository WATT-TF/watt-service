"""결과 기반 후속 호출을 코드로 만든다. 확실히 만들 수 있으면 LLM 후속 계획보다 먼저 쓴다(`followup`).

순위 결과의 값을 그대로 인자로 옮기므로 값을 새로 만들지 않고, 호출은 흐름이 같은 연결 검사를 거친다.
- 순위 행이 하나면 그 날짜 하루로 빠진 지표의 도구를 부른다(날짜형).
- 확실할 때만 만든다(`can_follow`). 질문이 순위로 고른 날과 지표를 잇지 않거나, 설비 범위·집계를 코드가 읽을 수 없으면 호출을 만들지 않아
  흐름이 `partial`을 낸다. 틀린 범위의 진짜 값이 `answered`로 나가는 것보다 낫다.
- 여러 행이면 빠진 지표를 순위의 마지막 값 경계로 조건부 평균한다(경계값형). 조건이 붙은 순위는 경계값으로 같은 날을 고를 수 없어 뺀다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any

from .base import PlannedCall, RankedCall
from .rules_plan import GENERATION, SETTLEMENT, SMP, SMP_KIND, UTILIZATION, WEATHER

_OPERATORS = {"top": ">=", "bottom": "<="}
_CONDITION_ARGS = ("condition_metric", "operator", "threshold")
_PERIOD_TOOLS = {GENERATION: "get_generation", UTILIZATION: "get_capacity_factor", SETTLEMENT: "get_settlement"}
_WEATHER = dict(WEATHER.values())
# 순위로 고른 날을 받는 표현: 그날·당일·"상위 N일의 …"·"최고일의 …"
LINKED = re.compile(
    r"그\s*날|당일|해당\s*(?:날|일)|(?:상위|하위)\s*\d+\s*(?:일|날)[^,.?!]*의|(?:최고|최저)(?:일|인\s*날)의|가장\s*\S+\s*날의"
)
# 코드가 읽지 못하는 설비 범위: 설치유형·제외 표현
UNSURE_SCOPE = re.compile(r"수상|지상|건물|제외|빼고|말고|뺀|이외")
_MEAN = re.compile(r"평균|비교")
_OTHER_AGGREGATION = re.compile(r"합계|합산|합은|누적|총|최댓값|최솟값|최대|최소")


def can_follow(question: str, ranked: Sequence[RankedCall]) -> bool:
    """코드 후속 호출을 만들어도 되는 질문인지. 여러 행(경계값형)이면 평균을 물을 때만이다."""
    text = unicodedata.normalize("NFKC", question)
    if not LINKED.search(text) or UNSURE_SCOPE.search(text):
        return False
    if all(len(rank.rows) == 1 for rank in ranked):
        return True
    return bool(_MEAN.search(text)) and not _OTHER_AGGREGATION.search(text)


def follow_calls(
    ranked: Sequence[RankedCall], labels: Sequence[str], facilities: Mapping[str, Any]
) -> tuple[PlannedCall, ...]:
    """`labels`: 빠진 지표의 도구 이름. `facilities`: 질문에서 읽은 설비 인자(없으면 빈 값)."""
    return tuple(call for rank in ranked for label in labels if (call := _call(rank, label, facilities)))


def _call(rank: RankedCall, label: str, facilities: Mapping[str, Any]) -> PlannedCall | None:
    if not rank.rows:
        return None
    scope = dict(facilities) or ({"facility_ids": rank.args["facility_ids"]} if rank.args.get("facility_ids") else {})
    if len(rank.rows) == 1:
        return _on_day(rank.rows[0].date, label, scope)
    if any(rank.args.get(name) is not None for name in _CONDITION_ARGS):
        return None
    args = {
        "target_metric": label,
        "aggregation": "mean",
        "condition_metric": rank.args.get("metric"),
        "operator": _OPERATORS[rank.args.get("order") or "top"],
        "threshold": rank.rows[-1].value,
        "start_date": rank.args.get("start_date"),
        "end_date": rank.args.get("end_date"),
    }
    return PlannedCall("get_conditional_summary", {**args, **scope})


def _on_day(day: str, label: str, scope: Mapping[str, Any]) -> PlannedCall | None:
    return period_call({"start_date": day, "end_date": day}, label, scope)


def period_call(span: Mapping[str, Any], label: str, scope: Mapping[str, Any]) -> PlannedCall | None:
    """지표의 기간 도구 호출. 기간 도구가 없는 지표면 None."""
    if label in _PERIOD_TOOLS:
        return PlannedCall(_PERIOD_TOOLS[label], {**span, **scope})
    if label == SMP:
        return PlannedCall("get_smp", {**span, "kind": SMP_KIND})
    if label in _WEATHER:
        return PlannedCall("get_weather", {**span, "metric": label, "aggregation": _WEATHER[label]})
    return None
