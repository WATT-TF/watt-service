"""`get_daily_ranking` — 항목의 날짜별 값 상위·하위 N일(조건 선택). 실행 함수는 도구 구현 task에서 붙인다."""

from __future__ import annotations

from .. import metrics as m
from ..declaration import (
    CONDITION_METRIC,
    FACILITY_IDS,
    OPERATOR,
    PERIOD,
    PERIOD_REQUIRED,
    THRESHOLD,
    Tool,
    ToolSpec,
    enum,
    frozen,
)

SPEC = ToolSpec(
    name="get_daily_ranking",
    description=(
        "항목의 날짜별 값 상위(top)·하위(bottom) n일을 구한다. 여러 설비면 발전량·추정정산액은 날짜별 합, "
        "이용률은 날짜별 평균이다. 동률은 날짜 오름차순. 조건(condition_metric·operator·threshold)은 "
        "셋 다 주거나 셋 다 생략한다."
    ),
    properties=frozen(
        {
            "metric": enum(m.names(m.RANKING_METRICS), "순위를 매길 항목"),
            **PERIOD,
            "facility_ids": FACILITY_IDS,
            "order": enum(m.ORDERS, "top 큰 값부터·bottom 작은 값부터", default=m.ORDERS[0]),
            "n": {
                "type": "integer",
                "minimum": m.RANKING_N_MIN,
                "maximum": m.RANKING_N_MAX,
                "default": m.RANKING_N_DEFAULT,
                "description": "돌려줄 날 수",
            },
            "condition_metric": CONDITION_METRIC,
            "operator": OPERATOR,
            "threshold": THRESHOLD,
        }
    ),
    required=("metric", *PERIOD_REQUIRED),
    all_or_none=(("condition_metric", "operator", "threshold"),),
)
TOOL = Tool(SPEC)
