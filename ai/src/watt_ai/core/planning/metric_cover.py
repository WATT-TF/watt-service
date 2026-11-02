"""질문이 말한 지표 중 계획의 어느 호출도 다루지 않은 것을 찾는다.

규칙 해석기 어휘표(`METRICS`)로 질문을 읽고, 호출의 지표 인자·도구 고유 지표와 대조한다. 값을 정하지 않고 재계획·후속 계획을
부를지만 정한다. 어휘가 넓어 뜻이 갈리는 지표(기온·일조·막연한 기상)는 대조하지 않는다 — 놓치면 지금과 같고, 잘못 잡으면 필요 없는
재계획이 생기기 때문이다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from .base import PlannedCall
from .rules import METRICS
from .rules_plan import METRIC_LABELS

_CHECKED = frozenset({"generation", "utilization", "settlement_estimate", "smp", "irradiance", "precipitation"})
_METRIC_ARGS = ("metric", "target_metric", "condition_metric")
_TOOL_METRIC = {
    "get_generation": METRIC_LABELS["generation"],
    "get_capacity_factor": METRIC_LABELS["utilization"],
    "get_settlement": METRIC_LABELS["settlement_estimate"],
    "get_smp": METRIC_LABELS["smp"],
}
# kWh/MJ 지표는 발전량·일사량으로 계산하고 이용률 어휘(`METRICS`)로 물은 질문에도 답할 수 있다
_EFFICIENCY = {"kwh_per_mj", "kwh_per_kw_mj"}
_EFFICIENCY_COVERS = frozenset(METRIC_LABELS[m] for m in ("generation", "utilization", "irradiance"))


def question_metrics(question: str) -> tuple[str, ...]:
    """질문에 나온 지표(규칙 해석기 이름)."""
    text = unicodedata.normalize("NFKC", question)
    return tuple(name for name, pattern in METRICS if re.search(pattern, text, re.I))


def uncalled_metrics(metrics: Sequence[str], calls: Sequence[PlannedCall]) -> tuple[str, ...]:
    """`metrics` 중 어느 호출도 다루지 않은 지표의 도구 이름. 대조하지 않는 지표는 뺀다."""
    called = {c.args[a] for c in calls for a in _METRIC_ARGS if isinstance(c.args.get(a), str)}
    called |= {_TOOL_METRIC[c.tool] for c in calls if c.tool in _TOOL_METRIC and not c.args.get("metric")}
    if called & _EFFICIENCY:
        called |= _EFFICIENCY_COVERS
    return tuple(METRIC_LABELS[m] for m in metrics if m in _CHECKED and METRIC_LABELS[m] not in called)
