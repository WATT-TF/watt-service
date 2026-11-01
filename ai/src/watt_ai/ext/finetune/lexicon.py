"""도구 인자 enum 값 → 질의 표현. 값(키)은 registry 선언의 enum과 같아야 한다(`check_lexicon`이 확인).

표현은 일반 업무 어휘로만 쓴다. 공개 질문 문장을 옮기지 않는다.
"""

from __future__ import annotations

from .vocab import Vocabulary

# get_weather (metric, aggregation, 표현)
WEATHER: tuple[tuple[str, str, str], ...] = (
    ("일사량", "sum", "일사량 합계"),
    ("일사량", "sum", "누적 일사량"),
    ("일사량", "mean", "하루 평균 일사량"),
    ("일사량", "max", "일사량이 최대였던 날"),
    ("일조시간", "sum", "일조시간 합계"),
    ("일조시간", "mean", "일평균 일조시간"),
    ("일조시간", "min", "일조시간이 최소였던 날"),
    ("강수량", "sum", "총 강수량"),
    ("강수량", "sum", "비 온 양 합계"),
    ("강수량", "max", "하루 강수량 최댓값"),
    ("평균기온", "mean", "평균기온"),
    ("평균기온", "min", "평균기온 최저일"),
    ("평균기온", "max", "평균기온 최고일"),
    ("최고기온", "max", "최고기온의 최댓값"),
    ("최고기온", "mean", "최고기온 평균"),
    ("최저기온", "min", "최저기온 최솟값"),
    ("최저기온", "mean", "최저기온 평균"),
    ("평균습도", "mean", "평균습도"),
    ("평균습도", "max", "습도 최고일"),
)

# get_monthly_series 의 기상·SMP 월 집계 (metric, aggregation, 표현)
MONTHLY_WEATHER: tuple[tuple[str, str, str], ...] = (
    ("일사량", "sum", "일사량 합계"),
    ("일조시간", "sum", "일조시간 합계"),
    ("강수량", "sum", "강수량 합계"),
    ("강수량", "max", "하루 최대 강수량"),
    ("평균기온", "mean", "평균기온"),
    ("최고기온", "max", "최고기온 최댓값"),
    ("최저기온", "min", "최저기온 최솟값"),
    ("평균습도", "mean", "평균습도"),
    ("SMP", "mean", "SMP 평균"),
    ("SMP", "max", "SMP 최댓값"),
)

# get_smp kind
SMP_KIND: dict[str, tuple[str, ...]] = {
    "주간평균": ("주간평균 SMP", "07~18시 주간 SMP", "낮 시간대(07~18시) SMP"),
    "일가중평균": ("일가중평균 SMP", "가중평균 SMP"),
    "단순평균": ("단순평균 SMP", "SMP 단순평균값"),
    "최대": ("일 최대 SMP", "하루 중 최고 SMP"),
    "최소": ("일 최소 SMP", "하루 중 최저 SMP"),
}

# 설비 항목 (facility_ids를 받는 지표)
FACILITY_METRIC: dict[str, tuple[str, ...]] = {
    "발전량": ("발전량", "발전 실적"),
    "이용률": ("이용률", "설비 이용률"),
    "추정정산액": ("추정 정산액", "예상 정산 금액"),
    "kwh_per_mj": ("일사량 1MJ당 발전량(kWh/MJ)",),
    "kwh_per_kw_mj": ("용량 1kW당 일사 효율(kWh/kW/MJ)",),
}

# 기상·SMP 항목 (설비와 무관, 날짜당 값 1개)
SHARED_METRIC: dict[str, tuple[str, ...]] = {
    "일사량": ("일사량",),
    "일조시간": ("일조시간",),
    "강수량": ("강수량", "비 온 양"),
    "평균기온": ("평균기온",),
    "최고기온": ("최고기온", "낮 최고기온"),
    "최저기온": ("최저기온", "아침 최저기온"),
    "평균습도": ("평균습도", "습도"),
    "SMP": ("SMP", "계통한계가격"),
}

# 조건 항목: (표현, 단위, 기준값 후보)
CONDITION: dict[str, tuple[str, str, tuple[float, ...]]] = {
    "일사량": ("일사량", "MJ/m²", (5, 10, 15, 20)),
    "일조시간": ("일조시간", "시간", (3, 6, 8, 10)),
    "강수량": ("강수량", "mm", (1, 5, 10, 30)),
    "평균기온": ("평균기온", "℃", (0, 10, 20, 25)),
    "최고기온": ("최고기온", "℃", (25, 30, 33)),
    "최저기온": ("최저기온", "℃", (-5, 0, 5)),
    "평균습도": ("평균습도", "%", (60, 70, 80, 90)),
    "평균풍속": ("평균풍속", "m/s", (2, 3, 5)),
    "평균전운량": ("평균전운량", "할", (3, 5, 7)),
    "SMP": ("SMP", "원/kWh", (100, 120, 150, 200)),
}

OPERATOR: dict[str, tuple[str, ...]] = {
    ">=": ("이상",),
    ">": ("초과", "넘는"),
    "<=": ("이하",),
    "<": ("미만",),
}

# 조건부 집계 대상 (target_metric, aggregation, 표현)
CONDITIONAL_TARGET: tuple[tuple[str, str, str], ...] = (
    ("발전량", "sum", "발전량 합계"),
    ("발전량", "mean", "하루 평균 발전량"),
    ("이용률", "mean", "평균 이용률"),
    ("추정정산액", "sum", "추정 정산액 합계"),
    ("SMP", "mean", "SMP 평균"),
    ("평균기온", "mean", "평균기온 평균"),
)

# 제공 데이터에 없는 항목 (refuse: item_not_in_data)
UNSUPPORTED_ITEMS: tuple[str, ...] = (
    "인버터 효율",
    "인버터 고장 이력",
    "설비 고장 횟수",
    "패널 표면 온도",
    "모듈 오염도",
    "REC 가격",
    "REC 수익",
    "실제 정산 금액",
    "유지보수 비용",
    "송전 손실률",
    "탄소 감축량",
    "미세먼지 농도",
    "풍력 발전량",
    "제주 SMP",
    "전력 수요량",
    "출력 제한 횟수",
    "모듈 교체 일정",
    "운영 인력 현황",
)


def check_lexicon(vocab: Vocabulary) -> list[str]:
    """표현 표의 값이 선언 enum에 있는지. 어긋난 항목 목록(비면 정상)."""
    problems: list[str] = []

    def need(values, tool: str, prop: str) -> None:
        allowed = set(vocab.enum(tool, prop))
        problems.extend(f"{tool}.{prop}: {v}" for v in values if v not in allowed)

    need({m for m, _, _ in WEATHER}, "get_weather", "metric")
    need({a for _, a, _ in WEATHER}, "get_weather", "aggregation")
    need(SMP_KIND, "get_smp", "kind")
    need(
        {m for m, _, _ in MONTHLY_WEATHER} | set(FACILITY_METRIC) - {"kwh_per_mj", "kwh_per_kw_mj"},
        "get_monthly_series",
        "metric",
    )
    need(set(FACILITY_METRIC) | set(SHARED_METRIC), "get_daily_ranking", "metric")
    need(CONDITION, "get_daily_ranking", "condition_metric")
    need(CONDITION, "get_conditional_summary", "condition_metric")
    need(OPERATOR, "get_conditional_summary", "operator")
    need({m for m, _, _ in CONDITIONAL_TARGET}, "get_conditional_summary", "target_metric")
    need({"kwh_per_mj", "kwh_per_kw_mj"}, "get_capacity_factor", "metric")
    return problems
